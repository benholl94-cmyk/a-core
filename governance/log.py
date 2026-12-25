"""Nachweis-Protokoll: nur anfügbare Datei, jede Zeile trägt die Prüfsumme der vorigen.

Neben dem Protokoll liegt eine Stand-Datei mit Anzahl und letzter Prüfsumme. So fällt
auch eine entfernte letzte Zeile auf. Wer beide Dateien passend neu schreibt, wird nur
durch einen Anker erkannt, der außerhalb des Datenordners aufbewahrt wird.
"""
import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

START = "0" * 64


class LogError(Exception):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class Log:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / "protokoll.jsonl"
        self.head = self.folder / "stand.json"

    @contextmanager
    def locked(self):
        """Nur ein Prozess liest und schreibt zugleich."""
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(self.folder / "sperre", "a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def read(self, anchor=None):
        """Alle Einträge, oder LogError, wenn etwas geändert oder entfernt wurde."""
        raw = self.path.read_bytes() if self.path.exists() else b""
        entries, previous = [], START
        lines = raw.split(b"\n")
        if lines.pop():
            raise LogError("Protokoll: Die letzte Zeile ist unvollständig.")
        for number, line in enumerate(lines, 1):
            try:
                entry = json.loads(line)
                body = {k: v for k, v in entry.items() if k != "hash"}
                valid = (canonical(entry).encode() == line and entry["nr"] == number
                         and entry["vorher"] == previous and entry["hash"] == digest(body))
            except (ValueError, KeyError, AttributeError, RecursionError):
                valid = False
            if not valid:
                raise LogError(f"Protokoll: Zeile {number} wurde geändert, "
                               "oder davor fehlt eine Zeile.")
            entries.append(entry)
            previous = entry["hash"]
        self._check_head(entries)
        if anchor is not None:
            self._check_anchor(entries, anchor)
        return entries

    def _check_head(self, entries):
        if self.head.exists():
            try:
                head = json.loads(self.head.read_text(encoding="utf-8"))
                count, last = int(head["nr"]), head["hash"]
            except (ValueError, KeyError, TypeError):
                raise LogError("Stand-Datei ist nicht lesbar.") from None
        else:
            count, last = 0, START
        # Ein Eintrag Vorsprung ist möglich, wenn der Kern zwischen beiden
        # Schreibvorgängen beendet wurde.
        if not 0 <= len(entries) - count <= 1:
            raise LogError(f"Protokoll: {len(entries)} Einträge vorhanden, {count} erwartet.")
        if last != (entries[count - 1]["hash"] if count else START):
            raise LogError("Protokoll und Stand-Datei passen nicht zusammen.")

    @staticmethod
    def _check_anchor(entries, anchor):
        number, _, value = anchor.partition(":")
        if not (number.isascii() and number.isdigit() and int(number) > 0 and value):
            raise LogError("Der Anker muss die Form NUMMER:PRÜFSUMME haben.")
        if int(number) > len(entries) or entries[int(number) - 1]["hash"] != value:
            raise LogError("Das Protokoll passt nicht zum Anker.")

    def append(self, entries, kind, data):
        """Fügt an die zuvor gelesenen Einträge an. Nur innerhalb von locked() aufrufen."""
        entry = {"nr": len(entries) + 1, "art": kind, "daten": data,
                 "zeit": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "vorher": entries[-1]["hash"] if entries else START}
        entry["hash"] = digest(entry)
        self._write(self.path, os.O_APPEND, canonical(entry) + "\n")
        temporary = self.folder / "stand.neu"
        self._write(temporary, os.O_TRUNC, canonical({"nr": entry["nr"], "hash": entry["hash"]}))
        os.replace(temporary, self.head)
        entries.append(entry)
        return entry

    @staticmethod
    def _write(path, mode, text):
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | mode, 0o600), "wb") as handle:
            handle.write(text.encode())
            handle.flush()
            os.fsync(handle.fileno())
