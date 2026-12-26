#!/usr/bin/env python3
"""CI-Wächter: prüft Bug-Register (.xlsx) und Supervisor selbstständig.

Nur Python-Standardbibliothek. Liest, prüft, berichtet. Schreibt ausschließlich
den Bericht. Sendet nichts, löscht nichts und erteilt keine Freigabe.

  python3 waechter.py --register Bug-Register.xlsx --supervisor supervisor_agent.py

Ende-Code: 0 bestanden, 1 Fehler gefunden, 2 unvollständig (etwas nicht geprüft).
"""
import argparse, collections, datetime as dt, hashlib, json, re, subprocess, sys, tempfile, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

N = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
FOLGE = ["Offen", "In Arbeit", "Behoben", "Geprüft"]
MAX_ENTPACKT = 50_000_000


def blaetter(pfad):
    """Alle Blätter als {Name: {Zeile: {Spalte: Text}}}."""
    with zipfile.ZipFile(pfad) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_ENTPACKT:
            raise ValueError("Datei ist entpackt zu groß")
        xml = lambda n: ET.fromstring(z.read(n))
        texte = ["".join(t.text or "" for t in si.iter(N + "t")) for si in xml("xl/sharedStrings.xml")] \
            if "xl/sharedStrings.xml" in z.namelist() else []
        ziel = {r.get("Id"): r.get("Target") for r in xml("xl/_rels/workbook.xml.rels")}
        aus = {}
        for s in xml("xl/workbook.xml").iter(N + "sheet"):
            t = ziel[s.get(R + "id")]
            zeilen = {}
            for c in xml(t.lstrip("/") if t.startswith("/") else "xl/" + t).iter(N + "c"):
                sp, ze = re.fullmatch(r"([A-Z]+)(\d+)", c.get("r")).groups()
                v = c.find(N + "v")
                if c.get("t") == "inlineStr":
                    w = "".join(x.text or "" for x in c.iter(N + "t"))
                elif v is None or v.text is None:
                    continue
                else:
                    w = texte[int(v.text)] if c.get("t") == "s" else v.text
                if w.strip():
                    zeilen.setdefault(int(ze), {})[sp] = w.strip()
            aus[s.get("name")] = zeilen
        return aus


def datum(w):
    try:
        return dt.date(1899, 12, 30) + dt.timedelta(days=int(float(w)))
    except (TypeError, ValueError):
        return None


def genannte_ids(text):
    """BUG-001 oder Bereich BUG-001–015."""
    m = re.fullmatch(r"BUG-(\d{3})(?:\s*(?:–|-|bis)\s*(?:BUG-)?(\d{3}))?", text or "")
    return [] if not m else [f"BUG-{i:03d}" for i in range(int(m[1]), int(m[2] or m[1]) + 1)]


def register_pruefen(pfad, heute, vorher=None):
    b = blaetter(pfad)
    bugs = [z for n, z in sorted(b["Bug-Register"].items()) if n > 1 and z.get("A")]
    prot = [z for n, z in sorted(b["Protokoll"].items()) if n > 1 and z.get("B")]
    strecken = [z for n, z in sorted(b["Strecken"].items()) if n > 1 and z.get("A")]
    ids = [z["A"] for z in bugs]
    letzte = {}
    for z in prot:
        # nur echte Statuswechsel: „Status X“ oder „→ X“, nicht „Geprüft erst nach …“
        kette = re.findall(r"(?:Status\s+|→\s*)(" + "|".join(FOLGE) + ")", z.get("C", ""))
        for i in genannte_ids(z["B"]):
            letzte.setdefault(i, None)
            if kette:
                letzte[i] = kette[-1]
    offen = lambda z: z.get("D") in ("Offen", "In Arbeit")
    p = []
    def neu(id_, regel, treffer, schwere="FEHLER"):
        p.append({"id": id_, "regel": regel, "treffer": treffer, "zustand": "OK" if not treffer else schwere})
    neu("S1", "Jede Bug-ID kommt genau einmal vor", [i for i, n in collections.Counter(ids).items() if n > 1])
    neu("S2", "Jede ID hat die Form BUG-nnn", [i for i in ids if not re.fullmatch(r"BUG-\d{3}", i)])
    neu("S3", "Status nur Offen, In Arbeit, Behoben, Geprüft", [z["A"] for z in bugs if z.get("D") not in FOLGE])
    neu("S4", "„Geprüft“ nur mit Nachweis", [z["A"] for z in bugs if z.get("D") == "Geprüft" and not z.get("J")])
    neu("S5", "Pflichtfelder sind gefüllt", [z["A"] for z in bugs if any(not z.get(k) for k in "EFGHI")])
    neu("S6", "Zuständig: Claude, Benjamin oder Extern", [z["A"] for z in bugs if z.get("F") not in ("Claude", "Benjamin", "Extern")])
    neu("S7", "Protokoll nennt gültige Kennungen", [z["B"] for z in prot if not re.match(r"(BUG|TEST|RA|PRC)-", z["B"])])
    neu("S8", "Kein offener Bug über seinem Termin", [z["A"] for z in bugs if offen(z) and (datum(z.get("E")) or heute) < heute], "HINWEIS")
    neu("S9", "Strecken deckungsgleich oder bewusst getrennt", [z["A"] for z in strecken if z.get("C") == "Nein"])
    neu("W1", "Jeder Bug steht im Protokoll", [i for i in ids if i not in letzte])
    neu("W2", "Register und letzter Protokoll-Status stimmen überein",
        [f"{z['A']}: Register {z.get('D')}, Protokoll {letzte[z['A']]}" for z in bugs if letzte.get(z["A"]) and letzte[z["A"]] != z.get("D")])
    nummern = {int(i[4:]) for i in ids if re.fullmatch(r"BUG-\d{3}", i)}
    neu("W3", "Nummern ohne Unterbrechung", [f"BUG-{n:03d}" for n in range(1, max(nummern, default=0) + 1) if n not in nummern])
    stand = {z["A"]: z.get("D") for z in bugs}
    if vorher:
        alt = vorher["register"]["stand"]
        neu("W4", "Kein Eintrag ist seit dem letzten Lauf verschwunden", sorted(set(alt) - set(stand)))
        neu("W5", "Kein Status ist zurückgefallen", [f"{i}: {alt[i]} → {s}" for i, s in stand.items()
            if i in alt and s in FOLGE and alt[i] in FOLGE and FOLGE.index(s) < FOLGE.index(alt[i])], "HINWEIS")
    zahl = collections.Counter(z.get("D") for z in bugs)
    return {"sha256": hashlib.sha256(Path(pfad).read_bytes()).hexdigest(), "gesamt": len(bugs),
            "zahlen": {k: zahl[k] for k in FOLGE}, "pruefungen": p, "stand": stand,
            "offene": [{"id": z["A"], "komponente": z.get("B"), "status": z.get("D"), "termin": str(datum(z.get("E")) or ""),
                        "zustaendig": z.get("F")} for z in bugs if z.get("D") != "Geprüft"]}


def supervisor_pruefen(pfad):
    with tempfile.TemporaryDirectory() as d:
        aus = Path(d) / "lauf.json"
        try:
            subprocess.run([sys.executable, str(Path(__file__).with_name("test_supervisor.py")), str(pfad), str(aus)],
                           timeout=300, capture_output=True)
            return json.loads(aus.read_text(encoding="utf-8"))
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--register"); a.add_argument("--supervisor")
    a.add_argument("--vorher", help="Bericht des letzten Laufs zum Vergleich")
    a.add_argument("--heute", type=dt.date.fromisoformat, default=dt.date.today())
    a.add_argument("--bericht", default="bericht.json")
    o = a.parse_args()
    fehlt, fehler = [], []
    reg = sup = None
    if o.register and Path(o.register).is_file():
        vor = json.loads(Path(o.vorher).read_text(encoding="utf-8")) if o.vorher and Path(o.vorher).is_file() else None
        try:
            reg = register_pruefen(o.register, o.heute, vor if vor and vor.get("register") else None)
            fehler += [f"{p['id']}: {', '.join(p['treffer'])}" for p in reg["pruefungen"] if p["zustand"] == "FEHLER"]
        except (KeyError, ValueError, zipfile.BadZipFile, ET.ParseError) as e:
            fehler.append(f"Register nicht lesbar: {e}")
    else:
        fehlt.append("Bug-Register")
    if o.supervisor and Path(o.supervisor).is_file():
        sup = supervisor_pruefen(o.supervisor)
        if not sup:
            fehler.append("Supervisor: Prüflauf ohne Ergebnis")
        elif sup["bestanden"] != sup["gesamt"]:
            fehler.append(f"Supervisor: {sup['gesamt'] - sup['bestanden']} von {sup['gesamt']} Prüfungen fehlgeschlagen")
    else:
        fehlt.append("Supervisor")
    urteil = "FEHLER" if fehler else "UNVOLLSTÄNDIG" if fehlt else "BESTANDEN"
    ber = {"waechter": "1.0.0", "zeit": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "urteil": urteil,
           "fehler": fehler, "nicht_geprueft": fehlt, "register": reg, "supervisor": sup,
           "befugnis": {"lesen": True, "pruefen": True, "berichten": True, "senden": False, "loeschen": False, "freigeben": False},
           "freigegeben": False, "freigabe": "nur durch ausdrückliches JA"}
    Path(o.bericht).write_text(json.dumps(ber, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Urteil:", urteil)
    for f in fehler: print(" FEHLER", f)
    for f in fehlt: print(" NICHT GEPRÜFT", f)
    if reg:
        for p in reg["pruefungen"]:
            print(f" {p['zustand']:8}{p['id']}  {p['regel']}" + (f": {', '.join(p['treffer'])}" if p["treffer"] else ""))
    if sup: print(f" Supervisor {sup['bestanden']}/{sup['gesamt']}")
    return 1 if fehler else 2 if fehlt else 0


if __name__ == "__main__":
    sys.exit(main())
