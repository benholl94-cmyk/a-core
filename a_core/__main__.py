import argparse
import json
import sys
from pathlib import Path

from . import render
from .checker import ApprovalError, check, redact, validate_approvals
from .mapper import ConceptError, map_concepts
from .reader import ReadError, read, resolve
from .rights import RightsError, check_rights


def run(repo, concepts, out, commit="HEAD", approvals=None, rights=None,
        exclude=(), with_code=False):
    commit = resolve(repo, commit)
    rights = check_rights(repo, commit, rights)  # vor dem Einlesen, vor jeder Ausgabe
    source = read(repo, commit, exclude)
    entries = check(source, map_concepts(source, concepts), approvals)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    # Bei Lücken können Aussage und Lernziel Zugangsdaten enthalten: weglassen.
    public = [{k: v for k, v in e.items() if e["status"] != "gap" or k not in ("statement", "goal")}
              for e in entries]
    for name, text in {
        "eintraege.json": json.dumps(public, ensure_ascii=False, indent=2) + "\n",
        "entwurf.md": render.onboarding(source, entries, rights, with_code=with_code),
        "freigegeben.md": render.onboarding(source, entries, rights, approved_only=True,
                                            with_code=with_code),
        "luecken.md": render.gaps(source, entries),
    }.items():
        # Zweite Sperre: Jede Ausgabe läuft durch die Ausblendung.
        (out / name).write_text(redact(text), encoding="utf-8")
    return source, entries


def main():
    parser = argparse.ArgumentParser(prog="a_core", description=__doc__)
    parser.add_argument("--repo", required=True, help="Git-Repository")
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--concept", required=True, help="Konzept als JSON")
    parser.add_argument("--rights", help="Bestätigung der Nutzungsrechte als JSON (Pflicht für den Lauf)")
    parser.add_argument("--approvals", help="Freigabedatei als JSON")
    parser.add_argument("--out", default="out")
    parser.add_argument("--exclude", action="append", default=[], metavar="PFAD",
                        help="Ordner oder Datei nicht auswerten (mehrfach möglich)")
    parser.add_argument("--with-code", action="store_true", help="Belegten Code im Entwurf abdrucken")
    parser.add_argument("--strict", action="store_true", help="Exit-Code 1 bei Lücken")
    args = parser.parse_args()
    try:
        concepts = json.loads(Path(args.concept).read_text(encoding="utf-8"))
        rights = json.loads(Path(args.rights).read_text(encoding="utf-8")) if args.rights else None
        approvals = None
        if args.approvals:
            approvals = validate_approvals(json.loads(Path(args.approvals).read_text(encoding="utf-8")))
        source, entries = run(args.repo, concepts, args.out, args.commit, approvals, rights,
                              args.exclude, args.with_code)
    except (ReadError, ConceptError, ApprovalError, RightsError, OSError, ValueError) as error:
        print(f"Fehler: {error}", file=sys.stderr)
        return 2
    count = {s: sum(e["status"] == s for e in entries) for s in ("approved", "draft", "gap")}
    print(f"Commit {source.commit[:12]}: {count['approved']} freigegeben, "
          f"{count['draft']} Entwurf, {count['gap']} Lücken, "
          f"{len(source.unreadable)} Dateien nicht lesbar")
    return 1 if args.strict and count["gap"] else 0


if __name__ == "__main__":
    sys.exit(main())
