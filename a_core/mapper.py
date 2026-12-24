"""Schritt 2, Zuordnen: Codestellen + Konzept -> Einträge mit Belegen."""
import re


class ConceptError(Exception):
    pass


def validate(concepts):
    if not isinstance(concepts, list):
        raise ConceptError("Das Konzept muss eine Liste sein.")
    seen = set()
    for number, item in enumerate(concepts, 1):
        if not isinstance(item, dict):
            raise ConceptError(f"Eintrag {number}: muss ein Objekt sein.")
        for key in ("concept", "statement"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise ConceptError(f"Eintrag {number}: Feld '{key}' fehlt oder ist leer.")
        for key in ("symbols", "keywords"):
            value = item.get(key, [])
            if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
                raise ConceptError(f"Eintrag {number}: '{key}' muss eine Liste von Texten sein.")
        if not isinstance(item.get("expect", {}), dict):
            raise ConceptError(f"Eintrag {number}: 'expect' muss ein Objekt sein.")
        if item["concept"] in seen:
            raise ConceptError(f"Begriff doppelt: {item['concept']}")
        seen.add(item["concept"])


def find(source, reference):
    """'Name', 'Klasse.name' oder 'pfad.py:Name'."""
    path, _, name = reference.rpartition(":")
    return [s for s in source.symbols if s.name == name and path in ("", s.file)]


def _evidence(symbol, match):
    return {"file": symbol.file, "lines": f"{symbol.start}-{symbol.end}",
            "symbol": symbol.name, "match": match}


def map_concepts(source, concepts):
    validate(concepts)
    entries = []
    for item in concepts:
        evidence, reasons = [], []
        # Symbole aus 'expect' sind ebenfalls Belege.
        for reference in dict.fromkeys([*item.get("symbols", []), *item.get("expect", {})]):
            hits = find(source, reference)
            if len(hits) == 1:
                evidence.append(_evidence(hits[0], "symbol"))
            elif hits:
                places = ", ".join(f"{h.file}:{h.start}" for h in hits)
                reasons.append(f"Symbol '{reference}' ist mehrdeutig: {places}")
            else:
                reasons.append(f"Symbol '{reference}' nicht gefunden")
        if not evidence and not reasons:
            for word in item.get("keywords", []):
                pattern = re.compile(rf"(?<![^\W_]){re.escape(word)}(?![^\W_])", re.I)
                for symbol in source.symbols:
                    hit = _evidence(symbol, "keyword")
                    if pattern.search(f"{symbol.name} {symbol.doc}") and hit not in evidence:
                        evidence.append(hit)
            if not evidence:
                reasons.append("Keine Codestelle gefunden")
        entries.append({
            "concept": item["concept"], "statement": item["statement"],
            "goal": item.get("goal", ""), "evidence": evidence, "commit": source.commit,
            "status": "gap" if reasons else "draft", "reasons": reasons,
            "expect": item.get("expect", {}),
        })
    return entries
