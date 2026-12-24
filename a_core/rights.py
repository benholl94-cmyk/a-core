"""Schritt 0, Nutzungsrechte: Ohne Bestätigung durch einen Menschen kein Lauf.

a.CORE bewertet Lizenzen nicht. Es prüft nur, ob eine Bestätigung vorliegt, ob sie
zu diesem Repository gehört und ob die Lizenzdateien seitdem unverändert sind.
"""
import hashlib
import json
import re
from datetime import date

from .reader import git, resolve, tree

LICENSE_FILE = re.compile(r"(^|/)(LICENSES/[^/]+|(UN)?LICEN[SC]E[^/]*|COPYING[^/]*|NOTICE[^/]*)$", re.I)


class RightsError(Exception):
    pass


def license_files(repo, commit):
    """Lizenzdateien des Commits als Liste aus (Pfad, Blob), auch aus Unterordnern."""
    return [(path, blob) for _, path, blob in tree(repo, commit)
            if LICENSE_FILE.search(path) and not path.endswith(".py")]


def rights_fingerprint(repo, commit):
    """Kennung aus erstem Commit (Identität des Repositorys) und Lizenzdateien."""
    if git(repo, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise RightsError("Das Repository ist unvollständig geklont. "
                          "Zuerst 'git fetch --unshallow' ausführen.")
    roots = sorted(git(repo, "rev-list", "--max-parents=0", commit).decode().split())
    content = json.dumps([roots, license_files(repo, commit)])
    return hashlib.sha256(content.encode()).hexdigest()


def check_rights(repo, commit, rights):
    """Gibt die gültige Bestätigung zurück oder bricht mit RightsError ab."""
    commit = resolve(repo, commit)
    fingerprint = rights_fingerprint(repo, commit)
    found = ", ".join(path for path, _ in license_files(repo, commit)) or "keine"
    template = json.dumps({"basis": "", "by": "", "date": "", "fingerprint": fingerprint})
    help_text = (f"\nGefundene Lizenzdateien: {found}"
                 f"\nNach Prüfung der Rechte ausfüllen und mit --rights übergeben:\n{template}")
    if rights is None:
        raise RightsError("Nutzungsrechte nicht bestätigt." + help_text)
    if not isinstance(rights, dict):
        raise RightsError("Die Rechtedatei muss ein Objekt sein." + help_text)
    for key in ("basis", "by", "date", "fingerprint"):
        if not isinstance(rights.get(key), str) or not rights[key].strip():
            raise RightsError(f"Rechtedatei: '{key}' fehlt oder ist leer." + help_text)
    try:
        if date.fromisoformat(rights["date"]).isoformat() != rights["date"]:
            raise ValueError
    except ValueError:
        raise RightsError("Rechtedatei: 'date' muss das Format JJJJ-MM-TT haben." + help_text) from None
    if rights["fingerprint"] != fingerprint:
        raise RightsError("Die Bestätigung gehört zu einem anderen Repository, "
                          "oder die Lizenzdateien wurden geändert." + help_text)
    return rights
