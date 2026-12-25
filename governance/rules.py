"""Richtlinienprüfung: Aktion -> 'erlaubt', 'ja' (JA nötig) oder 'abgelehnt'.

Was keine Regel ausdrücklich erlaubt, wird abgelehnt.
"""
from pathlib import PurePosixPath

NEEDS_YES = ("sendet", "loescht", "veroeffentlicht", "geld", "vertrag")
EFFECTS = ("liest", "aendert", "fuehrt_aus", *NEEDS_YES)
WITH_PATH = ("liest", "aendert", "loescht")
FIELDS = ("wirkung", "ziel", "zweig", "umgebung", "inhalt")


def clean_path(path):
    """Eindeutige Schreibweise ab der Wurzel des Repositorys oder None."""
    if (not isinstance(path, str) or not path or path.startswith("/") or "\\" in path
            or ".." in path.split("/") or any(ord(c) < 32 for c in path)):
        return None
    return str(PurePosixPath(path))


def inside(path, folders, fold=False):
    """fold: Groß- und Kleinschreibung gleich behandeln, wie auf macOS."""
    if fold:
        path, folders = path.casefold(), [f.casefold() for f in folders]
    return any(f == "." or path == f or path.startswith(f + "/") for f in folders)


def decide(index, name, order, action):
    """order: Auftrag mit agent, repo, zweig, stufe. Gibt (Entscheidung, Grund) zurück."""
    if set(action) != set(FIELDS) or not all(isinstance(v, str) for v in action.values()):
        return "abgelehnt", "Aktion ist unvollständig oder enthält unbekannte Felder"
    agent, effect = index["agenten"].get(name), action["wirkung"]
    if agent is None:
        return "abgelehnt", "Agent steht nicht im Index"
    if agent["status"] != "aktiv":
        return "abgelehnt", f"Agent ist {agent['status']}"
    if order["agent"] != name:
        return "abgelehnt", "Auftrag ist diesem Agenten nicht zugewiesen"
    if order["repo"] not in agent["repositories"]:
        return "abgelehnt", "Repository ist für den Agenten nicht eingetragen"
    if effect not in EFFECTS:
        return "abgelehnt", "Wirkung ist nicht eingeordnet"
    if effect not in agent["wirkungen"]:
        return "abgelehnt", "Wirkung ist für den Agenten nicht eingetragen"
    if effect != "liest" and order["stufe"] < 1:
        return "abgelehnt", "Es liegt noch keine Spezifikation vor"
    if not action["ziel"].strip():
        return "abgelehnt", "Ziel fehlt"
    if effect in WITH_PATH:
        path = clean_path(action["ziel"])
        if path is None or path != action["ziel"]:
            return "abgelehnt", "Pfad ist nicht eindeutig oder verlässt das Repository"
        if not inside(path, agent["pfade"]):
            return "abgelehnt", "Pfad ist für den Agenten nicht eingetragen"
        if ".git" in path.casefold().split("/"):
            # Auch Lesen: Dort können Zugangsdaten stehen.
            return "abgelehnt", "Pfad ist geschützt"
        if effect != "liest":
            protected = [*index["geschuetzt"], ".git"]
            # Auch ein Ordner über einem geschützten Pfad ist tabu.
            if inside(path, protected, fold=True) or any(inside(p, [path], fold=True)
                                                         for p in protected):
                return "abgelehnt", "Pfad ist geschützt"
            if action["zweig"] != order["zweig"]:
                return "abgelehnt", "Änderungen sind nur auf dem Arbeitszweig erlaubt"
    if effect in NEEDS_YES:
        return "ja", "Diese Wirkung braucht immer ein JA"
    if effect == "fuehrt_aus" and not (action["umgebung"] == "test"
                                       and index["befehle_in_testumgebung_ohne_ja"]):
        return "ja", "Dieser Befehl braucht ein JA"
    return "erlaubt", "Regel erfüllt"
