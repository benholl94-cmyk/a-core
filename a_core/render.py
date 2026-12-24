"""Ausgabe der geprüften Einträge als Markdown."""
from .checker import snippet

RIGHTS = "Nutzungsrechte: {basis}, bestätigt durch {by} am {date}"
LABEL = {"draft": "Entwurf, noch nicht freigegeben", "approved": "freigegeben"}


def onboarding(source, entries, rights, approved_only=False):
    wanted = ("approved",) if approved_only else ("approved", "draft")
    parts = ["# Onboarding" + ("" if approved_only else " (Entwurf)"), "",
             f"Stand des Quellcodes: `{source.commit}`", "", RIGHTS.format(**rights), ""]
    for entry in entries:
        if entry["status"] not in wanted:
            continue
        parts += [f"## {entry['concept']}", "", entry["statement"], ""]
        if entry["goal"]:
            parts += [f"**Lernziel:** {entry['goal']}", ""]
        status = LABEL[entry["status"]]
        if entry.get("approved_by"):
            status += f" durch {entry['approved_by']}"
        parts += [f"**Status:** {status}", ""]
        if entry.get("note"):
            parts += [f"**Hinweis:** {entry['note']}", ""]
        for evidence in entry["evidence"]:
            code = snippet(source, evidence)
            fence = "```"
            while fence in code:
                fence += "`"
            found = ", nur per Stichwort gefunden" if evidence["match"] == "keyword" else ""
            parts += [f"Beleg: `{evidence['file']}`, Zeilen {evidence['lines']}{found}", "",
                      f"{fence}python", code, fence, ""]
    return "\n".join(parts)


def gaps(source, entries):
    parts = ["# Lückenliste", "", f"Stand des Quellcodes: `{source.commit}`", ""]
    for entry in entries:
        if entry["status"] == "gap":
            parts += [f"## {entry['concept']}", "", *[f"- {r}" for r in entry["reasons"]], ""]
    if source.unreadable:
        parts += ["## Nicht lesbare Dateien", "",
                  *[f"- `{path}`: {why}" for path, why in source.unreadable], ""]
    if source.skipped:
        parts += ["## Nicht ausgewertete Dateien", "", *[f"- `{p}`" for p in source.skipped], ""]
    return "\n".join(parts)
