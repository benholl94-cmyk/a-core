"""Je Anforderung G1 bis G6 und G8 mindestens ein Test und ein Gegentest."""
import contextlib
import copy
import io
import json
import multiprocessing
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from governance.__main__ import main
from governance.core import Core, CoreError
from governance.index import AgentIndexError, validate_index
from governance.log import START, Log, LogError, canonical, digest
from governance.rules import decide

PHRASE = "nur-fuer-diesen-test"
SHIPPED = Path(__file__).resolve().parent.parent / "governance/agenten.json"
CRITERIA = ["Suche findet Notizen", "Leere Suche liefert nichts"]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=T", "-c", "user.email=t@example.invalid",
                           "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def index(**agent):
    entry = {"rolle": "Ändert Code", "version": "1", "wirkungen": ["liest", "aendert", "fuehrt_aus",
             "sendet", "loescht", "geld"], "repositories": ["demo"], "pfade": ["src", "governance"],
             "grenzen": {"minuten": 5, "runden": 5, "euro": 1}, "status": "aktiv"} | agent
    return {"hauptzweige": ["main"], "geschuetzt": ["governance", "src/fest"],
            "befehle_in_testumgebung_ohne_ja": False,
            "agenten": {"coder": entry, "fremd": copy.deepcopy(entry),
                        "geplant": {**entry, "status": "geplant"}}}


def _append_many(folder):
    for _ in range(10):
        Core(folder).stop("parallel")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo, self.data = self.root / "repo", self.root / "daten"
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        self.commit("Anfang")
        git(self.repo, "checkout", "-qb", "arbeit")
        self.core = Core(self.data)
        self.core.setup(PHRASE, rounds=1)
        self.core.activate_index(index(), PHRASE)

    def commit(self, text):
        (self.repo / "datei.txt").write_text(text, encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", text)
        return git(self.repo, "rev-parse", "HEAD")

    def order(self, stage=1):
        name = self.core.accept("Suche einbauen", "demo", self.repo, "arbeit")
        self.core.assign(name, "coder")
        if stage >= 1:
            self.core.specify(name, CRITERIA)
        if stage >= 2:
            self.head = self.commit(f"Arbeit an {name}")
            self.core.implemented(name)
        if stage >= 3:
            self.core.tested(name, self.head, 5, 0, "Lauf 1", PHRASE)
        if stage >= 4:
            self.core.validated(name, self.head, dict.fromkeys(CRITERIA, "Lauf 1"), PHRASE)
        return name

    def stage(self, name):
        return self.core.status().orders[name]["stufe"]

    def verdict(self, *args, agent="coder", **kwargs):
        return self.core.request(agent, *args, **kwargs)[0]

    def fails(self, pattern, call, *args, error=CoreError, **kwargs):
        with self.assertRaisesRegex(error, pattern):
            call(*args, **kwargs)


class G1Wortlaut(Base):
    def test_wording_survives_restart_unchanged(self):
        text = "Zeile 1\nÄnderung „Suche“ ∞"
        name = self.core.accept(text, "demo", self.repo, "arbeit")
        self.assertEqual(Core(self.data).status().orders[name]["wortlaut"], text)

    def test_changed_wording_is_detected_even_with_recomputed_chain(self):
        self.order(0)
        entries = [json.loads(line) for line in self.core.log.path.read_text().splitlines()]
        previous = START
        for entry in entries:
            if entry["art"] == "angenommen":
                entry["daten"]["wortlaut"] = "Alles löschen"
            entry["vorher"] = previous
            entry["hash"] = previous = digest({k: v for k, v in entry.items() if k != "hash"})
        self.core.log.path.write_text("".join(canonical(e) + "\n" for e in entries))
        self.core.log.head.write_text(canonical({"nr": len(entries), "hash": previous}))
        self.fails("Wortlaut", Core(self.data).status)

    def test_rejects_main_branch_missing_branch_and_data_inside_repo(self):
        self.fails("Hauptzweig", self.core.accept, "x", "demo", self.repo, "Main")
        self.fails("nicht lesbar", self.core.accept, "x", "demo", self.repo, "fehlt")
        inside = Core(self.repo / "daten")
        inside.setup(PHRASE, rounds=1)
        inside.activate_index(index(), PHRASE)
        self.fails("Datenordner", inside.accept, "x", "demo", self.repo, "arbeit")


    def test_rejects_other_spellings_of_main_branch(self):
        for branch in ("main~0", "main^0", "main^{commit}", "main@{0}"):
            with self.subTest(branch):
                self.fails("nicht lesbar", self.core.accept, "x", "demo", self.repo, branch)
        git(self.repo, "symbolic-ref", "refs/heads/tarnung", "refs/heads/main")
        self.fails("Verweis", self.core.accept, "x", "demo", self.repo, "tarnung")

    def test_work_branch_turned_into_link_blocks_order(self):
        name = self.order()
        git(self.repo, "symbolic-ref", "refs/heads/arbeit", "refs/heads/main")
        self.fails("Verweis", self.core.request, "coder", name, "liest", "src/a.py")

    def test_ordinary_branch_with_slash_is_accepted(self):
        git(self.repo, "branch", "claude/suche-1")
        self.assertEqual(self.core.accept("x", "demo", self.repo, "claude/suche-1"), "A1")


class G2Agenten(Base):
    def test_only_active_assigned_agent_gets_rights(self):
        name = self.order()
        self.assertEqual(self.verdict(name, "liest", "src/a.py"), "erlaubt")
        for agent in ("unbekannt", "fremd", "geplant"):
            self.assertEqual(self.verdict(name, "liest", "src/a.py", agent=agent), "abgelehnt")

    def test_unknown_or_inactive_agent_gets_no_order(self):
        name = self.order(0)
        self.fails("nicht im Index", self.core.assign, name, "unbekannt")
        self.fails("geplant", self.core.assign, name, "geplant")

    def test_deactivated_agent_loses_rights_in_running_order(self):
        name = self.order()
        self.core.activate_index(index(status="gesperrt"), PHRASE)
        self.assertEqual(self.verdict(name, "liest", "src/a.py"), "abgelehnt")

    def test_changed_index_needs_password(self):
        self.fails("Kennwort", self.core.activate_index, index(), "falsch-falsch-falsch")
        self.assertEqual(self.core.log.read()[-1]["art"], "fehlversuch")

    def test_index_rejects_typos_and_bad_values(self):
        for change in ({"pfade": ["../x"]}, {"pfade": ["/etc"]}, {"wirkungen": ["alles"]},
                       {"status": "an"}, {"extra": 1}, {"pfade": "src"},
                       {"grenzen": {"minuten": -1, "runden": 1, "euro": 1}},
                       {"grenzen": {"minuten": float("nan"), "runden": 1, "euro": 1}}):
            with self.subTest(change), self.assertRaises(AgentIndexError):
                validate_index(index(**change))

    def test_shipped_index_is_valid_and_grants_nothing(self):
        shipped = validate_index(json.loads(SHIPPED.read_text(encoding="utf-8")))
        self.assertNotIn("aktiv", [a["status"] for a in shipped["agenten"].values()])


class G3Rechte(Base):
    def test_shipped_index_protects_tests_and_guard(self):
        """Ein Agent darf die Prüfungen nicht abschwächen, an denen er gemessen wird."""
        shipped = json.loads(SHIPPED.read_text(encoding="utf-8"))
        shipped["agenten"]["coder-1"]["status"] = "aktiv"
        order = {"agent": "coder-1", "repo": "a-core", "zweig": "arbeit", "stufe": 1}

        def ask(path, effect="aendert"):
            action = {"wirkung": effect, "ziel": path, "zweig": "arbeit", "umgebung": "", "inhalt": ""}
            return decide(shipped, "coder-1", order, action)
        for path in ("tests", "tests/test_governance.py", "Tests/neu.py", "waechter/waechter.py",
                     "waechter/supervisor_agent.py", "governance/core.py", "a_core/reader.py",
                     ".github/workflows/tests.yml"):
            with self.subTest(path):
                self.assertEqual(ask(path), ("abgelehnt", "Pfad ist geschützt"))
        self.assertEqual(ask("tests/test_governance.py", "liest")[0], "erlaubt")
        self.assertEqual(ask("demo.py")[0], "erlaubt")

    def test_allows_change_on_work_branch(self):
        name = self.order()
        self.assertEqual(self.verdict(name, "aendert", "src/a.py", "arbeit"), "erlaubt")

    def test_rejects_everything_without_matching_rule(self):
        name = self.order()
        for effect, target, branch in (
                ("aendert", "src/a.py", "main"), ("aendert", "src/a.py", ""),
                ("aendert", "andere/a.py", "arbeit"), ("aendert", "src/../governance/core.py", "arbeit"),
                ("aendert", "/etc/passwd", "arbeit"), ("aendert", "src//a.py", "arbeit"),
                ("aendert", "governance/core.py", "arbeit"), ("aendert", "src/FEST/a.py", "arbeit"),
                ("loescht", "src", "arbeit"), ("loescht", "governance", "arbeit"),
                ("liest", "srcx/a.py", ""), ("liest", "", ""), ("vertrag", "x", ""),
                ("zaubert", "src/a.py", "arbeit")):
            with self.subTest(effect=effect, target=target, branch=branch):
                self.assertEqual(self.verdict(name, effect, target, branch), "abgelehnt")

    def test_rejects_path_through_symlink(self):
        name = self.order()
        (self.repo / "src").mkdir()
        (self.repo / "src/link").symlink_to("../governance")
        for committed in (False, True):
            if committed:
                self.commit("Symlink")
                (self.repo / "src/link").unlink()  # nur noch im Commit vorhanden
            for effect in ("liest", "aendert", "loescht"):
                with self.subTest(effect=effect, committed=committed):
                    self.assertEqual(self.verdict(name, effect, "src/link/core.py", "arbeit"), "abgelehnt")
        self.assertEqual(self.verdict(name, "aendert", "src/linker.py", "arbeit"), "erlaubt")

    def test_git_folder_cannot_be_read(self):
        name = self.order()
        self.core.activate_index(index(pfade=["."]), PHRASE)
        for path in (".git/config", ".GIT/config", "src/modul/.git/config"):
            with self.subTest(path):
                self.assertEqual(self.verdict(name, "liest", path), "abgelehnt")
        self.assertEqual(self.verdict(name, "liest", ".gitignore"), "erlaubt")

    def test_no_change_without_specification(self):
        self.assertEqual(self.verdict(self.order(0), "aendert", "src/a.py", "arbeit"), "abgelehnt")

    def test_test_environment_needs_yes_until_switched_on(self):
        name = self.order()
        self.assertEqual(self.verdict(name, "fuehrt_aus", "pytest", environment="test"), "ja")
        self.core.activate_index(index() | {"befehle_in_testumgebung_ohne_ja": True}, PHRASE)
        self.assertEqual(self.verdict(name, "fuehrt_aus", "pytest", environment="test"), "erlaubt")
        self.assertEqual(self.verdict(name, "fuehrt_aus", "pytest"), "ja")


class G4Ja(Base):
    def ask(self, name, content="Hallo"):
        return self.core.request("coder", name, "sendet", "a@example.invalid", content=content)

    def test_yes_allows_exactly_one_execution(self):
        name = self.order()
        verdict, _, token = self.ask(name)
        self.assertEqual(verdict, "ja")
        self.assertEqual(self.ask(name)[0], "ja")
        self.core.approve(token, PHRASE)
        self.assertEqual(self.ask(name)[0], "erlaubt")
        self.assertEqual(self.ask(name)[0], "ja")

    def test_yes_does_not_cover_other_content(self):
        name = self.order()
        self.core.approve(self.ask(name)[2], PHRASE)
        self.assertEqual(self.ask(name, "Anderer Text")[0], "ja")

    def test_yes_expires_with_new_commit_and_new_index(self):
        for change in (lambda: self.commit("neu"), lambda: self.core.activate_index(index(), PHRASE)):
            name = self.order(2)
            self.core.approve(self.ask(name)[2], PHRASE)
            change()
            self.assertEqual(self.ask(name)[0], "ja")

    def test_yes_expires_with_commit_before_it_is_read_in(self):
        name = self.order(1)
        self.core.approve(self.ask(name)[2], PHRASE)
        self.commit("neu")
        self.assertEqual(self.ask(name)[0], "ja")

    def test_yes_needs_password_and_open_request(self):
        token = self.ask(self.order())[2]
        self.fails("Kennwort", self.core.approve, token, "falsch-falsch-falsch")
        self.fails("keine offene", self.core.approve, "0" * 64, PHRASE)
        self.core.approve(token, PHRASE)
        self.fails("keine offene", self.core.approve, token, PHRASE)

    def test_delete_and_money_need_yes(self):
        name = self.order()
        self.assertEqual(self.verdict(name, "loescht", "src/a.py", "arbeit"), "ja")
        self.assertEqual(self.verdict(name, "geld", "10 Euro"), "ja")


class G5Nachweise(Base):
    def test_full_way_to_release(self):
        name = self.order(4)
        self.core.release(name, self.head, PHRASE)
        self.assertEqual(self.stage(name), 5)

    def test_tested_needs_password_right_commit_and_real_result(self):
        name = self.order(2)
        base = git(self.repo, "rev-parse", "main")
        for args in ((self.head, 5, 0, "Agent", "falsch-falsch-falsch"), (base, 5, 0, "Lauf", PHRASE),
                     (self.head, 0, 0, "Lauf", PHRASE), (self.head, 5, 1, "Lauf", PHRASE),
                     (self.head, 5, 0, "", PHRASE)):
            with self.subTest(args), self.assertRaises(CoreError):
                self.core.tested(name, *args)
        self.assertEqual(self.stage(name), 2)

    def test_implemented_needs_new_commit(self):
        self.fails("kein neuer Commit", self.core.implemented, self.order(1))

    def test_no_stage_can_be_skipped(self):
        name = self.order(2)
        self.fails("VALIDATED", self.core.release, name, self.head, PHRASE)
        self.fails("TESTED", self.core.validated, name, self.head, {}, PHRASE)

    def test_every_criterion_needs_evidence(self):
        name = self.order(3)
        self.fails("Kriterium|kriterium", self.core.validated, name, self.head,
                   {CRITERIA[0]: "Lauf"}, PHRASE)
        self.fails("Beleg", self.core.validated, name, self.head, dict.fromkeys(CRITERIA, " "), PHRASE)

    def test_new_commit_resets_every_later_stage(self):
        name = self.order(4)
        old = self.head
        self.core.release(name, old, PHRASE)
        self.commit("danach geändert")
        self.assertEqual(self.stage(name), 2)
        self.fails("TESTED|VALIDATED", self.core.release, name, old, PHRASE)

    def test_branch_back_at_start_resets_to_documented(self):
        name = self.order(3)
        git(self.repo, "reset", "-q", "--hard", "main")
        self.assertEqual(self.stage(name), 1)

    def test_ended_order_stays_ended(self):
        name = self.order()
        self.core.end(name, "GESCHEITERT", "Kein Weg gefunden")
        self.fails("beendet", self.core.implemented, name)
        self.fails("Endzustand", self.core.end, name, "RELEASED", "x")


class G6Protokoll(Base):
    def setUp(self):
        super().setUp()
        self.order()
        self.lines = self.core.log.path.read_bytes().splitlines(keepends=True)

    def test_untouched_log_passes_after_restart(self):
        anchor = Core(self.data).verify()
        self.core.stop("weiterer Eintrag")
        self.assertNotEqual(Core(self.data).verify(anchor), anchor)

    def test_any_changed_removed_or_swapped_line_is_detected(self):
        for number in range(len(self.lines)):
            changed, removed = self.lines[:], self.lines[:]
            changed[number] = changed[number].replace(b'"zeit":"2', b'"zeit":"3')
            del removed[number]
            for lines in (changed, removed):
                self.core.log.path.write_bytes(b"".join(lines))
                with self.subTest(number=number), self.assertRaises(LogError):
                    Core(self.data).verify()

    def test_changed_line_with_matching_own_checksum_is_detected(self):
        entry = json.loads(self.lines[2])
        entry["zeit"] = "2000-01-01T00:00:00+00:00"
        entry["hash"] = digest({k: v for k, v in entry.items() if k != "hash"})
        self.lines[2] = canonical(entry).encode() + b"\n"
        self.core.log.path.write_bytes(b"".join(self.lines))
        self.fails("Zeile 4", self.core.verify, error=LogError)

    def test_deleted_files_and_partial_line_are_detected(self):
        self.core.log.path.write_bytes(b"".join(self.lines)[:-5])
        self.fails("unvollständig", self.core.status, error=LogError)
        self.core.log.path.unlink()
        self.fails("erwartet", self.core.status, error=LogError)
        self.core.log.path.write_bytes(b"".join(self.lines))
        self.core.log.head.unlink()
        self.fails("erwartet", self.core.status, error=LogError)

    def test_anchor_detects_completely_rewritten_log(self):
        anchor = self.core.verify()
        for path in (self.core.log.path, self.core.log.head):
            path.unlink()
        self.core.setup(PHRASE, rounds=1)
        self.core.verify()  # ohne Anker unauffällig
        self.fails("Anker", self.core.verify, anchor, error=LogError)

    def test_crash_between_log_and_head_is_tolerated(self):
        head = self.core.log.head.read_bytes()
        self.core.stop("Absturz")
        self.core.log.head.write_bytes(head)
        self.assertEqual(Core(self.data).status().stopped, "Absturz")

    def test_secrets_never_reach_the_log(self):
        secret = "ghp_" + "a" * 36
        self.fails("Zugangsdaten", self.core.accept, f"Nutze {secret}", "demo", self.repo, "arbeit")
        self.fails("Zugangsdaten", self.core.request, "coder", "A1", "zaubert", secret)
        self.assertNotIn(secret, self.core.log.path.read_text())

    def test_parallel_processes_keep_one_chain(self):
        before = len(self.lines)
        context = multiprocessing.get_context("spawn")
        workers = [context.Process(target=_append_many, args=(self.data,)) for _ in range(4)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(len(Log(self.data).read()), before + 40)


class G8Stopp(Base):
    def test_stop_blocks_every_step_until_human_resumes(self):
        name = self.order(2)
        token = self.core.request("coder", name, "geld", "10 Euro")[2]
        self.core.stop("Halt")
        for call in (lambda: self.core.request("coder", name, "liest", "src/a.py"),
                     lambda: self.core.approve(token, PHRASE), lambda: self.core.implemented(name),
                     lambda: self.core.accept("x", "demo", self.repo, "arbeit"),
                     lambda: self.core.tested(name, self.head, 1, 0, "Lauf", PHRASE),
                     lambda: Core(self.data).assign(name, "coder")):
            self.fails("Stopp", call)
        self.fails("Kennwort", self.core.resume, "falsch-falsch-falsch")
        self.fails("Stopp", self.core.implemented, name)
        self.core.resume(PHRASE)
        self.assertEqual(self.verdict(name, "liest", "src/a.py"), "erlaubt")


class Befehle(Base):
    def call(self, *args, phrase=PHRASE):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("getpass.getpass", return_value=phrase), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["--daten", str(self.data), *map(str, args)])
        return code, out.getvalue(), err.getvalue()

    def test_whole_way_on_the_command_line(self):
        def ok(*args):
            code, out, err = self.call(*args)
            self.assertEqual((code, err), (0, ""), args)
            return out.strip()

        self.assertEqual(ok("annehmen", "Suche", "--repo", "demo", "--pfad", self.repo, "--zweig", "arbeit"), "A1")
        ok("zuweisen", "A1", "coder")
        ok("spezifizieren", "A1", "K1", "K2")
        head = self.commit("Arbeit")
        self.assertEqual(ok("umgesetzt", "A1"), head)
        send = ("aktion", "coder", "A1", "sendet", "ziel", "--inhalt", "Text")
        code, out, _ = self.call(*send)
        self.assertEqual(code, 3)
        token = out.split()[-1]
        self.assertIn(token, ok("status"))
        self.assertIn("Text", ok("ja", token))
        self.assertIn("ERLAUBT", ok(*send))
        self.assertEqual(self.call("aktion", "coder", "A1", "vertrag", "x")[0], 1)
        ok("getestet", "A1", "--commit", head, "--quelle", "Lauf", "--bestanden", 3, "--fehlgeschlagen", 0)
        evidence = self.root / "belege.json"
        evidence.write_text('{"K1": "Lauf", "K2": "Lauf"}', encoding="utf-8")
        ok("validiert", "A1", "--commit", head, "--belege", evidence)
        ok("freigeben", "A1", "--commit", head)
        self.assertIn("5 RELEASED", ok("status"))
        self.assertIn("unverändert", ok("pruefen"))

    def test_errors_give_exit_code_2(self):
        self.assertEqual(self.call("einrichten")[0], 2)
        self.assertEqual(self.call("index", SHIPPED, phrase="falsch-falsch-falsch")[0], 2)
        self.assertEqual(self.call("pruefen", "--anker", "1:falsch")[0], 2)

    def test_short_password_is_rejected(self):
        self.fails("12 Zeichen", Core(self.root / "neu").setup, "kurz")


if __name__ == "__main__":
    unittest.main()
