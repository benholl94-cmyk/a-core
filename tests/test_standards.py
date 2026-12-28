"""Die Neuprüfung selbst: Was nicht belegt ist, darf nie als bestanden gelten."""
import json
import tempfile
import unittest
from pathlib import Path

from governance.standards import FAILED, HERE, OPEN, PASSED, judge, judge_protection, load, unassigned

WANTED = json.loads((HERE / "zweigschutz.json").read_text(encoding="utf-8"))["rules"]


class Probe:
    """Ohne TestCase als Basis, damit die Testsuche die Proben nicht selbst ausführt."""

    def ok(self):
        pass

    def bad(self):
        self.fail("absichtlich")

    def skipped(self):
        self.skipTest("absichtlich")


def standard(method):
    # Der Name löst zu einem fertigen Testfall auf.
    case = type("Fall", (Probe, unittest.TestCase), {})(method)
    globals()["_" + method] = lambda: case
    return {"id": "X", "tests": [f"{__name__}._{method}"]}


class Neupruefung(unittest.TestCase):
    def test_passed_only_with_passing_tests(self):
        self.assertEqual(judge(standard("ok"))[0], PASSED)
        self.assertEqual(judge(standard("bad"))[0], FAILED)
        self.assertEqual(judge(standard("skipped"))[0], FAILED)
        self.assertEqual(judge({"id": "X", "tests": ["tests.gibt_es_nicht"]})[0], FAILED)
        self.assertEqual(judge({"id": "X", "tests": [], "offen": "Grund"})[0], OPEN)

    def test_file_needs_tests_or_reason(self):
        good = {"id": "X", "anforderung": "a", "kriterium": "k", "tests": ["t"]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "s.json"
            for items in ([{**good, "tests": []}], [{**good, "offen": "beides"}], [good, good],
                          [{**good, "extra": 1}]):
                path.write_text(json.dumps(items), encoding="utf-8")
                with self.subTest(items), self.assertRaises(ValueError):
                    load(path)

    def test_every_test_belongs_to_a_standard(self):
        standards = load()
        folder = HERE.parent / "tests"
        self.assertEqual(unassigned(standards, folder), [])
        without = [s for s in standards if s["id"] != "G8"]
        self.assertTrue(all("G8Stopp" in name for name in unassigned(without, folder)))
        self.assertTrue(unassigned(without, folder))

    @staticmethod
    def github(rules, detail):
        """Nachgebildetes GitHub mit Seiten zu je 100 Regeln."""
        def fetch(path):
            if "/rulesets/" in path:
                return detail
            page = int(path.rsplit("page=", 1)[1])
            return [{**rule, "ruleset_id": 1} for rule in rules][(page - 1) * 100:page * 100]
        return fetch

    def protection(self, rules, detail=None):
        return judge_protection("x/y", self.github(rules, {"bypass_actors": []} if detail is None else detail))[0]

    def test_protection_must_match_every_rule(self):
        self.assertEqual(self.protection(WANTED), PASSED)
        for number in range(len(WANTED)):
            self.assertEqual(self.protection(WANTED[:number] + WANTED[number + 1:]), FAILED)
        weaker = json.loads(json.dumps(WANTED))
        weaker[-1]["parameters"]["required_status_checks"].pop()
        self.assertEqual(self.protection(weaker), FAILED)

    def test_rules_on_later_pages_count(self):
        self.assertEqual(self.protection([{"type": "creation"}] * 100 + WANTED), PASSED)

    def test_bypass_is_never_passed(self):
        self.assertEqual(self.protection(WANTED, {"bypass_actors": [{"actor_id": 5}]}), FAILED)
        self.assertEqual(self.protection(WANTED, {}), OPEN)

    def test_unreachable_protection_is_not_passed(self):
        def broken(path):
            raise OSError("kein Netz")
        self.assertEqual(judge_protection("x/y", broken)[0], FAILED)

    def test_required_checks_match_workflows(self):
        workflow = (HERE.parent / ".github/workflows/tests.yml").read_text(encoding="utf-8")
        line = next(l for l in workflow.splitlines() if "python-version: [" in l)
        versions = json.loads(line.split(":", 1)[1])
        # Der Name des Jobs ist der Name der Prüfung auf GitHub.
        guard = (HERE.parent / ".github/workflows/waechter.yml").read_text(encoding="utf-8")
        self.assertIn("\njobs:\n  waechter:\n", guard)
        checks = next(r for r in WANTED if r["type"] == "required_status_checks")["parameters"]
        self.assertEqual([c["context"] for c in checks["required_status_checks"]],
                         [f"tests ({v})" for v in versions] + ["waechter"])


if __name__ == "__main__":
    unittest.main()
