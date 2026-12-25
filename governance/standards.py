"""Prüft alle Standards des Governance-Kerns in einem Lauf neu.

    python -m governance.standards [--zweigschutz BESITZER/REPOSITORY]

Ein Standard ist nur BESTANDEN, wenn seine Tests in diesem Lauf bestanden haben.
Frühere Ergebnisse zählen nicht. Exit-Code 1: ein Standard ist verletzt oder ohne
Begründung unbelegt.
"""
import argparse
import json
import os
import sys
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASSED, OPEN, FAILED = "BESTANDEN", "UNVOLLSTÄNDIG", "VERLETZT"


def load(path=HERE / "standards.json"):
    standards = json.loads(Path(path).read_text(encoding="utf-8"))
    ids = [s["id"] for s in standards]
    if len(set(ids)) != len(ids):
        raise ValueError("Eine Kennung kommt mehrfach vor.")
    for item in standards:
        if not {"id", "anforderung", "kriterium", "tests"} <= set(item) <= {
                "id", "anforderung", "kriterium", "tests", "offen"}:
            raise ValueError(f"{item['id']}: Feld fehlt oder ist unbekannt.")
        if bool(item["tests"]) == bool(item.get("offen")):
            raise ValueError(f"{item['id']}: Nötig sind entweder Tests oder eine Begründung unter 'offen'.")
    return standards


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


def judge(standard):
    """(Zustand, Erklärung) aus einem frischen Lauf der zugeordneten Tests."""
    if not standard["tests"]:
        return OPEN, standard["offen"]
    suite = unittest.defaultTestLoader.loadTestsFromNames(standard["tests"])
    result = unittest.TestResult()
    suite.run(result)
    # Ein Test mit mehreren fehlgeschlagenen Teilprüfungen zählt einmal.
    bad = sorted({str(test).split()[0] for test, _ in result.failures + result.errors}
                 | {str(test).split()[0] for test in result.unexpectedSuccesses})
    if bad:
        return FAILED, "Fehlgeschlagen: " + ", ".join(bad)
    if not result.testsRun:
        return FAILED, "Keine Tests gefunden"
    if result.skipped or result.expectedFailures:
        return FAILED, "Übersprungene Tests sind kein Nachweis"
    return PASSED, f"Tests: {result.testsRun}"


def unassigned(standards, folder):
    """Tests, die zu keinem Standard gehören: Sie würden sonst unbemerkt fehlen."""
    modules = [f"{Path(folder).name}.{path.stem}" for path in Path(folder).glob("test*.py")]
    found = [case.id() for case in cases(unittest.defaultTestLoader.loadTestsFromNames(modules))]
    names = [name for s in standards for name in s["tests"]]
    return sorted(t for t in found if not any(t == n or t.startswith(n + ".") for n in names))


def fetch(path):
    request = urllib.request.Request("https://api.github.com/repos/" + path,
                                     headers={"Accept": "application/vnd.github+json"})
    if os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    with urllib.request.urlopen(request, timeout=30) as answer:
        return json.load(answer)


def branch_rules(repo, fetch):
    """Alle Regeln des Hauptzweigs, über alle Seiten."""
    rules, page = [], 1
    while True:
        part = fetch(f"{repo}/rules/branches/main?per_page=100&page={page}")
        rules += part
        if len(part) < 100:
            return rules
        page += 1


def covers(wanted, actual):
    """Enthält actual alles aus wanted? Zusätzliche Angaben von GitHub stören nicht."""
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and all(k in actual and covers(v, actual[k]) for k, v in wanted.items())
    if isinstance(wanted, list):
        return isinstance(actual, list) and all(any(covers(w, a) for a in actual) for w in wanted)
    return type(wanted) is type(actual) and wanted == actual


def judge_protection(repo, fetch=fetch, path=HERE / "zweigschutz.json"):
    wanted = json.loads(Path(path).read_text(encoding="utf-8"))["rules"]
    try:
        rules = branch_rules(repo, fetch)
        # GitHub nennt Ausnahmen nur Konten mit Schreibrecht: Fehlt das Feld, ist es unbekannt.
        bypass = {number: fetch(f"{repo}/rulesets/{number}").get("bypass_actors")
                  for number in {rule["ruleset_id"] for rule in rules}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return FAILED, f"Nicht prüfbar: {error!r}"

    def missing(allowed):
        usable = [rule for rule in rules if allowed(bypass[rule["ruleset_id"]])]
        return [rule["type"] for rule in wanted if not covers([rule], usable)]

    # Regeln mit eingetragenen Ausnahmen schützen nicht und zählen deshalb nicht.
    if lacking := missing(lambda actors: not actors):
        return FAILED, "Fehlt, weicht ab oder hat Ausnahmen: " + ", ".join(lacking)
    if missing(lambda actors: actors == []):
        return OPEN, "Alle Regeln aktiv, Ausnahmen sind für dieses Konto nicht einsehbar"
    return PASSED, "Alle Regeln aktiv, keine Ausnahmen"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="governance.standards", description=__doc__.split("\n")[0])
    parser.add_argument("--zweigschutz", metavar="BESITZER/REPOSITORY",
                        help="Schutz des Hauptzweigs auf GitHub mitprüfen")
    args = parser.parse_args(argv)
    standards = load()
    rows = [(s["id"], s["anforderung"], *judge(s)) for s in standards]
    if args.zweigschutz:
        rows.append(("Z1", "Hauptzweig schützen", *judge_protection(args.zweigschutz)))
    else:
        rows.append(("Z1", "Hauptzweig schützen", OPEN, "In diesem Lauf nicht geprüft"))
    loose = unassigned(standards, HERE.parent / "tests")
    if loose:
        rows.append(("--", "Zuordnung", FAILED, "Tests ohne Standard: " + ", ".join(loose)))
    for name, title, state, note in rows:
        print(f"{name:3} {state:13} {title}: {note}")
    states = [row[2] for row in rows]
    total = FAILED if FAILED in states else OPEN if OPEN in states else PASSED
    print(f"\nGesamt: {total} ({states.count(PASSED)} bestanden, {states.count(OPEN)} unvollständig, "
          f"{states.count(FAILED)} verletzt)")
    return int(total == FAILED)


if __name__ == "__main__":
    sys.exit(main())
