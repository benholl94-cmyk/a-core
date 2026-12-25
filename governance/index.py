"""Agenten-Index: wer welche Wirkung in welchem Repository und Pfad haben darf."""
from .rules import EFFECTS, clean_path

STATUS = ("aktiv", "geplant", "gesperrt")
LIMITS = ("minuten", "runden", "euro")


class AgentIndexError(Exception):
    pass


def _texts(value):
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)


def _keys(item, wanted, where):
    if not isinstance(item, dict):
        raise AgentIndexError(f"{where}: muss ein Objekt sein.")
    # Unbekannte Felder ablehnen: Ein Tippfehler darf keine Grenze unbemerkt aufheben.
    if set(item) != set(wanted):
        wrong = ", ".join(sorted(set(item) ^ set(wanted)))
        raise AgentIndexError(f"{where}: Feld fehlt oder ist unbekannt: {wrong}")


def _paths(value, where):
    if not _texts(value) or any(clean_path(p) != p for p in value):
        raise AgentIndexError(f"{where}: muss eine Liste von Pfaden ab der Wurzel sein, '.' für alles.")


def validate_index(index):
    _keys(index, ("hauptzweige", "geschuetzt", "befehle_in_testumgebung_ohne_ja", "agenten"), "Index")
    if not _texts(index["hauptzweige"]) or not index["hauptzweige"]:
        raise AgentIndexError("Index: 'hauptzweige' muss mindestens einen Zweig nennen.")
    _paths(index["geschuetzt"], "Index 'geschuetzt'")
    if not isinstance(index["befehle_in_testumgebung_ohne_ja"], bool):
        raise AgentIndexError("Index: 'befehle_in_testumgebung_ohne_ja' muss true oder false sein.")
    if not isinstance(index["agenten"], dict):
        raise AgentIndexError("Index: 'agenten' muss ein Objekt sein.")
    for name, agent in index["agenten"].items():
        where = f"Agent '{name}'"
        if not name.strip():
            raise AgentIndexError("Index: Eine Kennung ist leer.")
        _keys(agent, ("rolle", "version", "wirkungen", "repositories", "pfade", "grenzen", "status"),
              where)
        for key in ("rolle", "version"):
            if not isinstance(agent[key], str) or not agent[key].strip():
                raise AgentIndexError(f"{where}: '{key}' fehlt oder ist leer.")
        for key in ("wirkungen", "repositories"):
            if not _texts(agent[key]):
                raise AgentIndexError(f"{where}: '{key}' muss eine Liste von Texten sein.")
        unknown = set(agent["wirkungen"]) - set(EFFECTS)
        if unknown:
            raise AgentIndexError(f"{where}: unbekannte Wirkung: {', '.join(sorted(unknown))}")
        _paths(agent["pfade"], f"{where} 'pfade'")
        _keys(agent["grenzen"], LIMITS, f"{where} 'grenzen'")
        if any(type(v) not in (int, float) or not 0 <= v < float("inf")
               for v in agent["grenzen"].values()):
            raise AgentIndexError(f"{where}: Grenzen müssen Zahlen ab 0 sein.")
        if agent["status"] not in STATUS:
            raise AgentIndexError(f"{where}: Status muss {', '.join(STATUS)} sein.")
    return index
