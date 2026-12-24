"""Vorführung: erster Lauf, Freigabe, danach eine Codeänderung.

Das Beispielprojekt wird in ein temporäres Git-Repository kopiert.
"""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from a_core.__main__ import run
from a_core.rights import rights_fingerprint

HERE = Path(__file__).resolve().parent


def commit(repo, message):
    env = os.environ | {f"GIT_{who}_{key}": value for who in ("AUTHOR", "COMMITTER") for key, value in
                        (("NAME", "Beispiel"), ("EMAIL", "beispiel@example.invalid"),
                         ("DATE", "2026-01-01T00:00:00Z"))}
    for args in (["add", "-A"], ["-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                                 "commit", "-qm", message]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env)


def show(title, entries):
    print(f"\n{title}")
    for e in entries:
        why = "; ".join(e["reasons"]) or e.get("note", "")
        print(f"  {e['status']:<9} {e['concept']:<16} {why}")


def main():
    concepts = json.loads((HERE / "example/concept.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "project"
        shutil.copytree(HERE / "example/project", repo)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        commit(repo, "Erster Stand")
        # Steht hier für die Rechtedatei, die sonst ein Mensch nach Prüfung ausfüllt.
        rights = {"basis": "Beispielcode dieses Projekts", "by": "Demo", "date": "2026-01-01",
                  "fingerprint": rights_fingerprint(repo, "HEAD")}
        _, entries = run(repo, concepts, HERE / "out/1-erster-lauf", rights=rights)
        show("1. Erster Lauf", entries)

        # Steht hier für die Freigabedatei, die sonst ein Mensch pflegt.
        approvals = {e["concept"]: {"by": "Demo", "fingerprint": e["fingerprint"]}
                     for e in entries if e["concept"] in ("Sitzung", "Notiz speichern")}
        _, entries = run(repo, concepts, HERE / "out/2-nach-freigabe", approvals=approvals, rights=rights)
        show("2. Nach simulierter Freigabe von zwei Einträgen", entries)

        for name, old, new in (("session.py", "SESSION_MINUTES = 30", "SESSION_MINUTES = 60"),
                               ("store.py", "return len(self._notes)", "return len(self._notes) - 1")):
            path = repo / "notes" / name
            path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
        commit(repo, "Verhalten geändert")
        _, entries = run(repo, concepts, HERE / "out/3-nach-codeaenderung", approvals=approvals, rights=rights)
        show("3. Nach Codeänderung (Sitzung 60 Minuten, Nummern ab 0)", entries)


if __name__ == "__main__":
    main()
