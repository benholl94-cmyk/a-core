"""Governance-Kern, Stufe 1: entscheidet über Aufträge und Aktionen von Coder-Agenten."""
import argparse
import getpass
import json
import sys
from pathlib import Path

from a_core.reader import ReadError

from .core import ENDS, STAGES, Core, CoreError
from .index import AgentIndexError
from .log import LogError


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _phrase():
    # Nur im Terminal abfragen: Als Option stünde das Kennwort in der Befehlshistorie.
    return getpass.getpass("Kennwort: ")


def build_parser():
    parser = argparse.ArgumentParser(prog="governance", description=__doc__)
    parser.add_argument("--daten", required=True, help="Ordner für das Protokoll, außerhalb der Repositories")
    commands = parser.add_subparsers(dest="command", required=True, metavar="BEFEHL")

    def add(name, text, *arguments):
        command = commands.add_parser(name, help=text)
        for argument in arguments:
            command.add_argument(argument, **({"required": True} if argument.startswith("--") else {}))
        return command

    add("einrichten", "Kennwort festlegen (Mensch)")
    add("index", "Agenten-Index aktivieren (Mensch)", "datei")
    add("annehmen", "Auftrag annehmen", "wortlaut", "--repo", "--pfad", "--zweig")
    add("zuweisen", "Auftrag einem Agenten geben", "auftrag", "agent")
    add("spezifizieren", "Abnahmekriterien festlegen", "auftrag").add_argument("kriterium", nargs="+")
    add("umgesetzt", "Commit auf dem Arbeitszweig einlesen", "auftrag")
    tested = add("getestet", "Testnachweis eintragen (Mensch)", "auftrag", "--commit", "--quelle")
    tested.add_argument("--bestanden", type=int, required=True)
    tested.add_argument("--fehlgeschlagen", type=int, required=True)
    add("validiert", "Belege je Kriterium eintragen (Mensch)", "auftrag", "--commit", "--belege")
    add("freigeben", "JA zu genau diesem Commit (Mensch)", "auftrag", "--commit")
    add("beenden", "Auftrag ohne Freigabe abschließen", "auftrag", "--grund"
        ).add_argument("--zustand", choices=ENDS, required=True)
    action = add("aktion", "Entscheidung über eine Aktion holen", "agent", "auftrag", "wirkung", "ziel")
    for name in ("--zweig", "--umgebung", "--inhalt"):
        action.add_argument(name, default="")
    add("ja", "Eine angefragte Aktion erlauben (Mensch)", "kennung")
    add("stopp", "Alles anhalten", "grund")
    add("weiter", "Stopp aufheben (Mensch)")
    add("status", "Agenten, Aufträge und offene Anfragen zeigen")
    commands.add_parser("pruefen", help="Protokoll prüfen und Anker ausgeben").add_argument("--anker")
    return parser


def show(state):
    print(f"Stopp: {state.stopped}" if state.stopped is not None else "Kein Stopp aktiv")
    print("\nAgenten")
    for name, agent in (state.index or {"agenten": {}})["agenten"].items():
        print(f"  {name:<12} {agent['status']:<9} {agent['rolle']}")
    print("\nAufträge")
    for name, order in state.orders.items():
        stage = order["ende"] or f"{order['stufe']} {STAGES[order['stufe']]}"
        print(f"  {name:<4} {stage:<14} {order['agent'] or 'ohne Agent'}  "
              f"{(order['commit'] or '')[:12]}  {order['wortlaut']!r}")
        if order.get("hinweis"):
            print(f"       {order['hinweis']}")
    print("\nWartet auf ein JA")
    for token, item in state.requests.items():
        if not item["ja"]:
            print(f"  {token}\n    {item['auftrag']} {item['agent']} "
                  f"{json.dumps(item['aktion'], ensure_ascii=False)}")


def execute(core, args):
    c = args.command
    if c == "einrichten":
        phrase = _phrase()
        if getpass.getpass("Kennwort wiederholen: ") != phrase:
            raise CoreError("Die Kennwörter stimmen nicht überein.")
        core.setup(phrase)
    elif c == "index":
        core.activate_index(_json(args.datei), _phrase())
    elif c == "annehmen":
        print(core.accept(args.wortlaut, args.repo, args.pfad, args.zweig))
    elif c == "zuweisen":
        core.assign(args.auftrag, args.agent)
    elif c == "spezifizieren":
        core.specify(args.auftrag, args.kriterium)
    elif c == "umgesetzt":
        print(core.implemented(args.auftrag))
    elif c == "getestet":
        core.tested(args.auftrag, args.commit, args.bestanden, args.fehlgeschlagen, args.quelle, _phrase())
    elif c == "validiert":
        core.validated(args.auftrag, args.commit, _json(args.belege), _phrase())
    elif c == "freigeben":
        core.release(args.auftrag, args.commit, _phrase())
    elif c == "beenden":
        core.end(args.auftrag, args.zustand, args.grund)
    elif c == "aktion":
        verdict, reason, token = core.request(args.agent, args.auftrag, args.wirkung, args.ziel,
                                              args.zweig, args.umgebung, args.inhalt)
        print({"erlaubt": "ERLAUBT", "ja": "JA NÖTIG", "abgelehnt": "ABGELEHNT"}[verdict] + f": {reason}")
        if verdict == "ja":
            print(token)
        return {"erlaubt": 0, "ja": 3, "abgelehnt": 1}[verdict]
    elif c == "ja":
        item = core.status().requests.get(args.kennung)
        if item is None:
            raise CoreError("Zu dieser Kennung liegt keine offene Anfrage vor.")
        print(json.dumps(item["aktion"], ensure_ascii=False, indent=2))
        core.approve(args.kennung, _phrase())
    elif c == "stopp":
        core.stop(args.grund)
    elif c == "weiter":
        core.resume(_phrase())
    elif c == "status":
        show(core.status())
    elif c == "pruefen":
        anchor = core.verify(args.anker)
        print(f"Protokoll unverändert. Anker: {anchor}" if anchor else "Das Protokoll ist leer.")
    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return execute(Core(args.daten), args)
    except (CoreError, LogError, AgentIndexError, ReadError, OSError, ValueError) as error:
        print(f"Fehler: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
