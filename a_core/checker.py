"""Schritt 3, Prüfen: Einträge -> Status 'draft', 'gap' oder 'approved'.

'approved' entsteht nur aus einer Freigabe, die ein Mensch in der Freigabedatei
eingetragen hat. Sie gilt, solange Aussage und belegter Code unverändert sind.
"""
import hashlib
import json
import re

from .mapper import find

class ApprovalError(Exception):
    pass


SECRETS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    re.compile(r"""(?i)(password|passwort|passwd|secret|token|api_?key)\w*["']?\]?"""
               r"""\s*(:\s*\w+\s*)?[:=]\s*[rbuf]*["'][^"'\s]{8,}["']"""),
]


def has_secret(text):
    return any(pattern.search(text) for pattern in SECRETS)


def redact(text):
    for pattern in SECRETS:
        text = pattern.sub("[ausgeblendet]", text)
    return text


def snippet(source, evidence):
    """Belegter Text oder None, wenn Datei oder Zeilen nicht existieren."""
    lines = source.files.get(evidence["file"])
    start, end = (int(n) for n in evidence["lines"].split("-"))
    if lines is None or not 1 <= start <= end <= len(lines):
        return None
    return "\n".join(lines[start - 1:end])


def fingerprint(entry, snippets):
    content = [entry["statement"], entry["goal"],
               [[e["file"], e["symbol"], s] for e, s in zip(entry["evidence"], snippets)]]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()


def validate_approvals(approvals):
    if not isinstance(approvals, dict):
        raise ApprovalError("Die Freigabedatei muss ein Objekt sein.")
    for number, item in enumerate(approvals.values(), 1):
        if not isinstance(item, dict):
            raise ApprovalError(f"Freigabe {number}: muss ein Objekt sein.")
        for key in ("by", "fingerprint"):
            if not isinstance(item.get(key, ""), str):
                raise ApprovalError(f"Freigabe {number}: '{key}' muss Text sein.")
    return approvals


def check(source, entries, approvals=None):
    approvals = validate_approvals({} if approvals is None else approvals)
    for entry in entries:
        reasons = entry["reasons"]
        snippets = [snippet(source, e) for e in entry["evidence"]]
        if not snippets and not reasons:
            reasons.append("Kein Beleg vorhanden")
        if None in snippets:
            reasons.append("Beleg verweist auf nicht vorhandene Zeilen")
        texts = [entry["concept"], entry["statement"], entry["goal"], *filter(None, snippets)]
        if any(has_secret(text) for text in texts):
            reasons.append("Mögliche Zugangsdaten in Aussage oder Beleg")
        for reference, wanted in entry.pop("expect").items():
            hits = find(source, reference)
            if len(hits) != 1:
                continue  # bereits beim Zuordnen gemeldet
            if not hits[0].has_value:
                reasons.append(f"Wert von '{reference}' ist nicht direkt lesbar")
            elif (type(hits[0].value), hits[0].value) != (type(wanted), wanted):
                # Den gefundenen Wert nicht ausgeben: Er könnte vertraulich sein.
                reasons.append(f"Wert von '{reference}' weicht vom Konzept ab")
        entry["fingerprint"] = "" if None in snippets else fingerprint(entry, snippets)
        approval = approvals.get(entry["concept"], {})
        if reasons:
            entry["status"] = "gap"
            # Begriff und Gründe erscheinen in der Lückenliste.
            entry["concept"] = redact(entry["concept"])
            entry["reasons"] = [redact(reason) for reason in reasons]
        elif approval.get("by") and approval.get("fingerprint") == entry["fingerprint"]:
            entry["status"], entry["approved_by"] = "approved", approval["by"]
        else:
            entry["status"] = "draft"
            if approval:
                entry["note"] = "Freigabe verfallen: Aussage oder Code wurde geändert"
    return entries
