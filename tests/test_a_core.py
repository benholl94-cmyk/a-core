import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from a_core.__main__ import run
from a_core.checker import check, has_secret
from a_core.mapper import ConceptError, map_concepts
from a_core.reader import ReadError, read
from a_core.rights import RightsError, check_rights, rights_fingerprint
from demo import commit


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        self.out = Path(self.tmp.name) / "out"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)

    def write(self, **files):
        for name, content in files.items():
            data = content if isinstance(content, bytes) else content.encode()
            (self.repo / f"{name}.py").write_bytes(data)
        commit(self.repo, "x")

    def rights(self, **changes):
        return {"basis": "Test", "by": "P", "date": "2026-01-01",
                "fingerprint": rights_fingerprint(self.repo, "HEAD")} | changes

    def one(self, approvals=None, **item):
        concept = {"concept": "C", "statement": "S"} | item
        source = read(self.repo)
        return check(source, map_concepts(source, [concept]), approvals)[0]


class Reader(Base):
    def test_reads_commit_not_working_tree(self):
        self.write(a="X = 1\n")
        (self.repo / "a.py").write_text("X = 2\n")
        self.assertEqual(read(self.repo).symbols[0].value, 1)

    def test_older_commit(self):
        self.write(a="X = 1\n")
        old = read(self.repo).commit
        self.write(a="X = 2\n")
        self.assertEqual(read(self.repo, old).symbols[0].value, 1)

    def test_unreadable_files_are_reported(self):
        self.write(bad="def f(:\n", latin=b"x = '\xff'\n", ok="X = 1\n")
        source = read(self.repo)
        self.assertEqual({p for p, _ in source.unreadable}, {"bad.py", "latin.py"})
        self.assertEqual(len(source.symbols), 1)

    def test_lines_include_decorator_and_survive_form_feed(self):
        self.write(a="A = 1\n\x0c\n@dec\ndef f():\n    pass\n")
        entry = self.one(symbols=["f"])
        self.assertEqual(entry["evidence"][0]["lines"], "3-5")

    def test_definitions_in_blocks_are_found(self):
        self.write(a="if a:\n    def f1(): pass\nelif b:\n    def f2(): pass\nelse:\n    def f3(): pass\n"
                     "try:\n    def f4(): pass\nexcept E:\n    def f5(): pass\nelse:\n    def f6(): pass\n"
                     "finally:\n    def f7(): pass\nwith c:\n    def f8(): pass\nfor i in x:\n    def f9(): pass\n"
                     "while y:\n    def f10(): pass\nmatch z:\n    case 1:\n        def f11(): pass\n"
                     "class K:\n    if a:\n        def m(self): pass\n"
                     "def outer():\n    if a:\n        def local(): pass\n")
        names = [s.name for s in read(self.repo).symbols]
        self.assertEqual(names, [f"f{n}" for n in range(1, 12)] + ["K", "K.m", "outer"])

    def test_unknown_commit(self):
        self.write(a="X = 1\n")
        with self.assertRaises(ReadError):
            read(self.repo, "--help")


    def test_exclude(self):
        for folder in ("tests", "tests2", "src/tests"):
            (self.repo / folder).mkdir(parents=True)
            (self.repo / folder / "x.py").write_text("X = 1\n")
        (self.repo / "tests/data.txt").write_text("x")
        self.write(a="X = 1\n", bad="def f(:\n")
        source = read(self.repo, exclude=["./tests/", "bad.py"])
        self.assertEqual(sorted(source.files), ["a.py", "src/tests/x.py", "tests2/x.py"])
        self.assertEqual((source.unreadable, source.skipped), ([], []))
        self.assertEqual(source.excluded, {"tests": 2, "bad.py": 1})
        for wrong in ("test", "", ".", "/tests"):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ReadError, "nicht gefunden"):
                read(self.repo, exclude=["tests", wrong])


class Mapping(Base):
    def test_missing_and_ambiguous_symbol_are_gaps(self):
        self.write(a="def f(): pass\n", b="def f(): pass\n")
        self.assertIn("nicht gefunden", self.one(symbols=["g"])["reasons"][0])
        self.assertIn("mehrdeutig", self.one(symbols=["f"])["reasons"][0])
        self.assertEqual(self.one(symbols=["b.py:f"])["status"], "draft")

    def test_one_missing_symbol_blocks_whole_entry(self):
        self.write(a="def f(): pass\n")
        self.assertEqual(self.one(symbols=["f", "g"])["status"], "gap")

    def test_keyword_matches_whole_words(self):
        self.write(a="def save_note(): pass\ndef unsaved(): pass\n")
        entry = self.one(keywords=["save"])
        self.assertEqual([e["symbol"] for e in entry["evidence"]], ["save_note"])

    def test_no_reference_is_gap(self):
        self.write(a="X = 1\n")
        self.assertEqual(self.one()["status"], "gap")

    def test_invalid_concepts(self):
        self.write(a="X = 1\n")
        source = read(self.repo)
        good = {"concept": "C", "statement": "S"}
        for bad in ({}, [{}], [{"concept": "C"}], [good, good], [good | {"symbols": "f"}]):
            with self.subTest(bad=bad), self.assertRaises(ConceptError):
                map_concepts(source, bad)


class Checking(Base):
    def test_expected_value(self):
        self.write(a="X = 1\nY = f()\n")
        self.assertEqual(self.one(expect={"X": 1})["status"], "draft")
        for wrong in ({"X": 2}, {"X": True}, {"Y": 1}, {"Z": 1}):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.one(expect=wrong)["status"], "gap")

    def test_conditional_constant_is_never_confirmed(self):
        self.write(a="if a:\n    X = 1\ntry:\n    Y = 1\nexcept E:\n    Y = 2\n")
        self.assertIn("nicht direkt lesbar", self.one(expect={"X": 1})["reasons"][0])
        self.assertIn("mehrdeutig", self.one(expect={"Y": 1})["reasons"][0])

    def test_approval_only_from_human_record(self):
        self.write(a="def f(): return 1\n")
        mark = self.one(symbols=["f"])["fingerprint"]
        ok = {"C": {"by": "P", "fingerprint": mark}}
        self.assertEqual(self.one(symbols=["f"])["status"], "draft")
        self.assertEqual(self.one(ok, symbols=["f"])["status"], "approved")
        self.assertEqual(self.one({"C": {"fingerprint": mark}}, symbols=["f"])["status"], "draft")

    def test_approval_expires_only_when_evidence_or_statement_changes(self):
        self.write(a="def f(): return 1\n")
        ok = {"C": {"by": "P", "fingerprint": self.one(symbols=["f"])["fingerprint"]}}
        self.write(a="\n\ndef f(): return 1\n", b="X = 1\n")
        self.assertEqual(self.one(ok, symbols=["f"])["status"], "approved")
        self.assertEqual(self.one(ok, symbols=["f"], statement="neu")["status"], "draft")
        self.write(a="def f(): return 2\n")
        entry = self.one(ok, symbols=["f"])
        self.assertEqual(entry["status"], "draft")
        self.assertIn("verfallen", entry["note"])

    def test_approval_cannot_override_gap(self):
        self.write(a="X = 1\n")
        mark = self.one(expect={"X": 2})["fingerprint"]
        self.assertEqual(self.one({"C": {"by": "P", "fingerprint": mark}}, expect={"X": 2})["status"], "gap")

    def test_secrets_are_detected(self):
        planted = ["AKIA" + "A" * 16, "ghp_" + "a" * 36, "-----BEGIN RSA " + "PRIVATE KEY-----",
                   "db_password = 'hunter2hunter2'", 'API_KEY: str = "abcdefgh1234"',
                   '{"token": "abcdefgh1234"}', "cfg['secret'] = 'abcdefgh1234'"]
        for text in planted:
            with self.subTest(text=text):
                self.assertTrue(has_secret(text))
        for text in ("token = load_token()", "password = ''", "Der Token wird geprüft."):
            with self.subTest(text=text):
                self.assertFalse(has_secret(text))


class Rights(Base):
    def refused(self, rights, text):
        with self.assertRaisesRegex(RightsError, text):
            check_rights(self.repo, "HEAD", rights)

    def test_missing_or_incomplete(self):
        self.write(a="X = 1\n")
        self.refused(None, "nicht bestätigt")
        self.refused([], "Objekt")
        for key in ("basis", "by", "date", "fingerprint"):
            self.refused(self.rights(**{key: " "}), key)
            self.refused(self.rights(**{key: 1}), key)
        for day in ("gestern", "2026-13-01", "20260101"):
            self.refused(self.rights(date=day), "JJJJ-MM-TT")
        self.assertTrue(check_rights(self.repo, "HEAD", self.rights()))

    def test_nothing_is_written_without_rights(self):
        self.write(a="X = 1\n")
        with self.assertRaises(RightsError):
            run(self.repo, [], self.out)
        self.assertFalse(self.out.exists())

    def test_survives_code_change_but_not_license_change(self):
        (self.repo / "LICENSE").write_text("MIT")
        self.write(a="X = 1\n")
        rights = self.rights()
        self.write(a="X = 2\n", license_tools="X = 1\n")
        self.assertTrue(check_rights(self.repo, "HEAD", rights))
        (self.repo / "vendor").mkdir()
        (self.repo / "vendor/COPYING.txt").write_text("GPL")
        commit(self.repo, "x")
        self.refused(rights, "vendor/COPYING.txt")
        (self.repo / "vendor/COPYING.txt").unlink()
        (self.repo / "LICENSE").write_text("proprietär")
        commit(self.repo, "x")
        self.refused(rights, "geändert")

    def test_exclude_does_not_hide_license_files(self):
        self.write(a="X = 1\n")
        rights = self.rights()
        (self.repo / "vendor").mkdir()
        (self.repo / "vendor/LICENSE").write_text("GPL")
        commit(self.repo, "x")
        with self.assertRaisesRegex(RightsError, "vendor/LICENSE"):
            run(self.repo, [], self.out, rights=rights, exclude=["vendor"])

    def test_not_valid_for_other_repository(self):
        self.write(a="X = 1\n")
        rights = self.rights()
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        subprocess.run(["git", "init", "-q", str(other)], check=True)
        (other / "b.py").write_text("Y = 1\n")
        commit(other, "x")
        with self.assertRaisesRegex(RightsError, "anderen Repository"):
            check_rights(other, "HEAD", rights)

    def test_shallow_clone_is_refused(self):
        self.write(a="X = 1\n")
        self.write(a="X = 2\n")
        shallow = Path(self.tmp.name) / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth=1", self.repo.as_uri(), str(shallow)], check=True)
        with self.assertRaisesRegex(RightsError, "unshallow"):
            check_rights(shallow, "HEAD", None)


class EndToEnd(Base):
    def test_example(self):
        shutil.copytree(ROOT / "example/project", self.repo, dirs_exist_ok=True)
        commit(self.repo, "x")
        concepts = json.loads((ROOT / "example/concept.json").read_text(encoding="utf-8"))
        source, entries = run(self.repo, concepts, self.out, rights=self.rights())
        self.assertEqual([e["status"] for e in entries], ["draft"] * 3 + ["gap"] * 3)
        self.assertEqual([p for p, _ in source.unreadable], ["notes/legacy.py"])
        output = "".join(p.read_text(encoding="utf-8") for p in self.out.iterdir())
        self.assertNotIn("beispiel-kein-echter-token", output)
        draft = (self.out / "entwurf.md").read_text(encoding="utf-8")
        self.assertNotIn("PDF-Export", draft)
        self.assertNotIn("500 Zeichen", draft)
        self.assertNotIn("## ", (self.out / "freigegeben.md").read_text(encoding="utf-8"))

    def test_draft_lists_evidence_and_prints_code_only_on_request(self):
        self.write(a="X = 1\ndef f():\n    return 'inhalt'\n", b="Y = 1\n")
        item = {"concept": "A", "statement": "S", "symbols": ["X", "f"]}

        def draft(**options):
            run(self.repo, [item], self.out, rights=self.rights(), exclude=["b.py"], **options)
            return (self.out / "entwurf.md").read_text(encoding="utf-8")
        short = draft()
        self.assertIn("- `X` in `a.py`, Zeile 1\n- `f` in `a.py`, Zeilen 2-3\n", short)
        self.assertNotIn("inhalt", short)
        self.assertIn("inhalt", draft(with_code=True))
        self.assertIn("- `b.py` (Dateien: 1)", (self.out / "luecken.md").read_text(encoding="utf-8"))

    def test_secret_never_reaches_any_output(self):
        secret = "ghp_" + "a" * 36
        self.write(a=f"def f():\n    return '{secret}'\n", bad=f"x = '{secret}' (:\n")
        items = [{"concept": "A", "statement": "S", "symbols": ["f"]},
                 {"concept": "B", "statement": f"nutze {secret}", "symbols": ["f"]},
                 {"concept": secret, "statement": "S", "symbols": ["f"]},
                 {"concept": "D", "statement": "S", "symbols": [secret]}]
        run(self.repo, items, self.out, rights=self.rights(), with_code=True)
        for path in self.out.iterdir():
            self.assertNotIn(secret, path.read_text(encoding="utf-8"), path.name)

    def test_cli_exit_codes(self):
        self.write(a="def f(): pass\n")
        concept = Path(self.tmp.name) / "c.json"
        rights = Path(self.tmp.name) / "r.json"
        rights.write_text(json.dumps(self.rights()))

        def cli(items, *extra, rights=rights):
            concept.write_text(json.dumps(items))
            return subprocess.run([sys.executable, "-m", "a_core", "--repo", str(self.repo), "--concept",
                                   str(concept), "--out", str(self.out), *(["--rights", str(rights)] if rights else []),
                                   *extra], cwd=ROOT,
                                  capture_output=True).returncode
        gap = [{"concept": "C", "statement": "S"}]
        self.assertEqual(cli(gap, rights=None), 2)
        self.assertFalse(self.out.exists())
        self.assertEqual(cli(gap), 0)
        self.assertEqual(cli(gap, "--strict"), 1)
        self.assertEqual(cli([{}]), 2)
        self.assertEqual(cli(gap, "--exclude", "fehlt"), 2)
        approvals = Path(self.tmp.name) / "a.json"
        for bad in ("{", "[]", "null", '["x"]', '{"C": "Name"}', '{"C": {"by": 1}}',
                    '{"C": {"fingerprint": []}}'):
            with self.subTest(bad=bad):
                approvals.write_text(bad)
                self.assertEqual(cli(gap, "--strict", "--approvals", str(approvals)), 2)
        approvals.write_text("{}")
        self.assertEqual(cli(gap, "--approvals", str(approvals)), 0)


if __name__ == "__main__":
    unittest.main()
