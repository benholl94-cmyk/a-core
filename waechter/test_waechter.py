#!/usr/bin/env python3
"""Der Wächter prüft sich selbst: jeder eingebaute Fehler muss gefunden werden."""
import copy, datetime as dt, sys, tempfile, zipfile
from pathlib import Path
from xml.sax.saxutils import escape
import waechter as w

HEUTE = dt.date(2026, 12, 26)
T = Path(tempfile.mkdtemp())
OK = {"Bug-Register": [["ID"], *[[f"BUG-{i:03d}", "K", "S", st, "46400", "Claude", "A", "U", "M", "N"]
                                 for i, st in ((1, "Geprüft"), (2, "Behoben"), (3, "Offen"))]],
      "Protokoll": [["Datum"], ["46380", "BUG-001–003", "Angelegt. Status Offen", "Claude"],
                    ["46381", "BUG-001", "Offen → In Arbeit → Behoben → Geprüft", "Claude"], ["46381", "BUG-002", "Status Behoben", "Claude"]],
      "Strecken": [["A"], ["x", "y", "Ja"], ["x", "z", "Getrennt (gewollt)"]]}


def lauf(b, vorher=None):
    p = T / "t.xlsx"
    M = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {M} xmlns:r="{w.R[1:-1]}"><sheets>' + "".join(
            f'<sheet name="{n}" sheetId="{i}" r:id="r{i}"/>' for i, n in enumerate(b)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
                   "".join(f'<Relationship Id="r{i}" Target="worksheets/s{i}.xml"/>' for i in range(len(b))) + "</Relationships>")
        for i, zeilen in enumerate(b.values()):
            z.writestr(f"xl/worksheets/s{i}.xml", f"<worksheet {M}><sheetData>" + "".join(
                f'<row r="{r}">' + "".join(f'<c r="{chr(65 + c)}{r}" t="inlineStr"><is><t>{escape(v)}</t></is></c>' for c, v in enumerate(ze)) + "</row>"
                for r, ze in enumerate(zeilen, 1)) + "</sheetData></worksheet>")
    return {p["id"]: p["zustand"] for p in w.register_pruefen(p, HEUTE, vorher)["pruefungen"]}


def setze(blatt, z, s, wert):
    def f(b): b[blatt][z][s] = wert
    return f


ALT = {"register": {"stand": {"BUG-001": "Geprüft", "BUG-002": "Geprüft", "BUG-009": "Offen"}}}
FAELLE = [("fehlerfreies Register", None, None, None),
          ("Ankündigung ist kein Statuswechsel", None, setze("Protokoll", 3, 2, "Status Offen → Behoben; Geprüft erst später"), None), ("doppelte ID", "S1", setze("Bug-Register", 2, 0, "BUG-001"), None),
          ("falsche ID", "S2", setze("Bug-Register", 2, 0, "BUG-2"), None), ("falscher Status", "S3", setze("Bug-Register", 2, 3, "Fertig"), None),
          ("Geprüft ohne Nachweis", "S4", setze("Bug-Register", 1, 9, ""), None), ("Pflichtfeld leer", "S5", setze("Bug-Register", 1, 7, ""), None),
          ("fremde Zuständigkeit", "S6", setze("Bug-Register", 1, 5, "Niemand"), None), ("ungültige Kennung im Protokoll", "S7", setze("Protokoll", 1, 1, "alle"), None),
          ("überfällig", "S8", setze("Bug-Register", 3, 4, "46000"), None), ("Strecke Nein", "S9", setze("Strecken", 1, 2, "Nein"), None),
          ("Bug fehlt im Protokoll", "W1", setze("Protokoll", 1, 1, "BUG-001–002"), None), ("Status weicht vom Protokoll ab", "W2", setze("Bug-Register", 2, 3, "Offen"), None),
          ("Nummer übersprungen", "W3", setze("Bug-Register", 3, 0, "BUG-004"), None), ("Eintrag verschwunden", "W4", None, ALT), ("Status zurückgefallen", "W5", None, ALT)]
schlecht = 0
for name, soll, tu, vor in FAELLE:
    b = copy.deepcopy(OK)
    if tu: tu(b)
    r = lauf(b, vor)
    gut = r[soll] != "OK" if soll else all(v == "OK" for v in r.values())
    schlecht += not gut
    print("BESTANDEN" if gut else "FEHLER   ", soll or "—", name)
print(f"{len(FAELLE) - schlecht}/{len(FAELLE)}")
sys.exit(bool(schlecht))
