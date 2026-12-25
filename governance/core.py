"""Kern: führt Aufträge durch die Stufen und entscheidet über jede Aktion.

Einziger Speicher ist das Protokoll. Der Zustand wird vor jedem Schritt daraus neu
berechnet, deshalb wirkt keine Änderung am Protokoll vorbei. Der Kern führt selbst
nichts aus: Er entscheidet nur.
"""
import hashlib
import hmac
import os
from contextlib import contextmanager
from pathlib import Path

from a_core.checker import has_secret
from a_core.reader import ReadError, git, resolve, tree

from .index import validate_index
from .log import Log, digest
from .rules import FIELDS, WITH_PATH, decide, inside

STAGES = ("ANGENOMMEN", "DOCUMENTED", "IMPLEMENTED", "TESTED", "VALIDATED", "RELEASED")
ENDS = ("UNVOLLSTÄNDIG", "GESCHEITERT", "GESTOPPT")
ROUNDS = 600_000


class CoreError(Exception):
    pass


def _strings(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def _need(value, name):
    if not isinstance(value, str) or not value.strip():
        raise CoreError(f"{name} fehlt oder ist leer.")
    return value


def _derive(phrase, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", phrase.encode(), bytes.fromhex(salt), rounds).hex()


class State:
    """Aus dem Protokoll berechneter Zustand."""

    def __init__(self, entries):
        self.key = self.index = self.stopped = None
        self.orders, self.requests = {}, {}
        for entry in entries:
            self.apply(entry["art"], entry["daten"])

    def apply(self, kind, data):
        getattr(self, "_" + kind)(data)

    def _eingerichtet(self, d):
        self.key = d

    def _index(self, d):
        self.index = d["index"]
        self.requests.clear()

    def _drop_requests(self, order):
        self.requests = {k: r for k, r in self.requests.items() if r["auftrag"] != order}

    def _angenommen(self, d):
        if hashlib.sha256(d["wortlaut"].encode()).hexdigest() != d["sha256"]:
            raise CoreError(f"Wortlaut von {d['auftrag']} passt nicht zur Prüfsumme.")
        self.orders[d["auftrag"]] = {**d, "stufe": 0, "ende": None, "agent": None,
                                     "kriterien": [], "commit": None}

    def _zugewiesen(self, d):
        self.orders[d["auftrag"]]["agent"] = d["agent"]

    def _spezifiziert(self, d):
        self.orders[d["auftrag"]].update(kriterien=d["kriterien"], stufe=1)

    def _umgesetzt(self, d):
        self.orders[d["auftrag"]].update(commit=d["commit"], stufe=2)

    def _zurueckgesetzt(self, d):
        self.orders[d["auftrag"]].update(commit=d["commit"], stufe=d["stufe"])
        self._drop_requests(d["auftrag"])

    def _getestet(self, d):
        self.orders[d["auftrag"]]["stufe"] = 3

    def _validiert(self, d):
        self.orders[d["auftrag"]]["stufe"] = 4

    def _freigegeben(self, d):
        self.orders[d["auftrag"]]["stufe"] = 5

    def _beendet(self, d):
        self.orders[d["auftrag"]]["ende"] = d["zustand"]
        self._drop_requests(d["auftrag"])

    def _angefragt(self, d):
        self.requests[d["kennung"]] = {**d, "ja": False}

    def _ja(self, d):
        self.requests[d["kennung"]]["ja"] = True

    def _erlaubt(self, d):
        # Ein JA gilt für genau eine Ausführung.
        self.requests.pop(d["kennung"], None)

    def _abgelehnt(self, d):
        pass

    def _fehlversuch(self, d):
        pass

    def _stopp(self, d):
        self.stopped = d["grund"]

    def _fortgesetzt(self, d):
        self.stopped = None


class Core:
    def __init__(self, folder):
        self.log = Log(folder)

    # Grundlagen

    @contextmanager
    def _step(self, setup=False, while_stopped=False):
        with self.log.locked():
            self.entries = self.log.read()
            self.state = State(self.entries)
            if setup == bool(self.state.key):
                raise CoreError("Der Kern ist bereits eingerichtet." if setup
                                else "Der Kern ist noch nicht eingerichtet.")
            if self.state.stopped is not None and not while_stopped:
                raise CoreError(f"Stopp ist aktiv: {self.state.stopped}")
            yield self.state

    def _record(self, kind, **data):
        # Das Protokoll lässt sich nicht bereinigen: Zugangsdaten gar nicht erst aufnehmen.
        if any(has_secret(text) for text in _strings(data)):
            raise CoreError("Mögliche Zugangsdaten in der Eingabe. Nichts wurde gespeichert.")
        self.log.append(self.entries, kind, data)
        # Zustand aus demselben Weg berechnen wie nach einem Neustart.
        self.state.apply(kind, data)

    def _human(self, phrase, step):
        key = self.state.key
        if not hmac.compare_digest(_derive(phrase, key["salz"], key["runden"]), key["wert"]):
            self._record("fehlversuch", schritt=step)
            raise CoreError("Kennwort ist falsch. Der Versuch steht im Protokoll.")

    def _order(self, name, stage=None):
        order = self.state.orders.get(name)
        if order is None:
            raise CoreError(f"Auftrag '{name}' ist unbekannt.")
        if order["ende"]:
            raise CoreError(f"Auftrag {name} ist beendet: {order['ende']}")
        self._sync(order)
        if stage is not None and order["stufe"] != stage:
            raise CoreError(f"Auftrag {name} steht auf {STAGES[order['stufe']]}, "
                            f"nötig ist {STAGES[stage]}.")
        return order

    @staticmethod
    def _head(order):
        ref = "refs/heads/" + order["zweig"]
        try:
            # Nur echte Zweignamen: 'main~0' oder 'main@{0}' meinen sonst den Hauptzweig.
            git(order["pfad"], "check-ref-format", ref)
            commit = resolve(order["pfad"], ref)
            target = git(order["pfad"], "for-each-ref", "--format=%(symref)", ref).strip()
        except ReadError as error:
            raise CoreError(f"Arbeitszweig '{order['zweig']}' ist nicht lesbar: {error}") from None
        if target:
            raise CoreError(f"Arbeitszweig '{order['zweig']}' ist nur ein Verweis auf einen anderen Zweig.")
        return commit

    @staticmethod
    def _through_link(order, path, head):
        """Führt der Pfad über einen Symlink, im Commit oder im Arbeitsverzeichnis?"""
        links = [p for mode, p, _ in tree(order["pfad"], head) if mode == "120000"]
        if inside(path, links, fold=True):
            return True
        place = Path(order["pfad"])
        for part in path.split("/"):
            place /= part
            if place.is_symlink():
                return True
        return False

    @staticmethod
    def _is_work(order, commit):
        """Neuer Commit, der auf dem Ausgangsstand aufbaut."""
        base = order["ausgang"]
        return commit != base and git(order["pfad"], "merge-base", base, commit).decode().strip() == base

    def _sync(self, order):
        """Ein neuer Commit setzt den Auftrag zurück, frühere Nachweise gelten nicht mehr."""
        if order["stufe"] < 2:
            return
        head = self._head(order)
        if head != order["commit"]:
            try:
                work = self._is_work(order, head)
            except ReadError:  # kein gemeinsamer Ursprung
                work = False
            self._record("zurueckgesetzt", auftrag=order["auftrag"], commit=head,
                         stufe=2 if work else 1)

    # Einrichtung, nur durch einen Menschen

    def setup(self, phrase, rounds=ROUNDS):
        if len(phrase) < 12:
            raise CoreError("Das Kennwort braucht mindestens 12 Zeichen.")
        with self._step(setup=True):
            salt = os.urandom(16).hex()
            self._record("eingerichtet", salz=salt, runden=rounds,
                         wert=_derive(phrase, salt, rounds))

    def activate_index(self, index, phrase):
        """Speichert den Index im Protokoll. Spätere Änderungen an der Datei wirken nicht."""
        validate_index(index)
        with self._step():
            self._human(phrase, "index")
            self._record("index", index=index, pruefsumme=digest(index))

    # Lebenszyklus

    def accept(self, text, repo, path, branch):
        _need(text, "Wortlaut")
        _need(repo, "Repository")
        with self._step() as state:
            if state.index is None:
                raise CoreError("Es ist kein Index aktiv.")
            if branch.casefold() in {b.casefold() for b in state.index["hauptzweige"]}:
                raise CoreError("Der Hauptzweig kann kein Arbeitszweig sein.")
            path = Path(path).resolve()
            if self.log.folder.resolve().is_relative_to(path):
                raise CoreError("Der Datenordner darf nicht im Repository liegen: "
                                "Agenten könnten ihn sonst ändern.")
            name = f"A{len(state.orders) + 1}"
            order = {"pfad": str(path), "zweig": _need(branch, "Arbeitszweig")}
            self._record("angenommen", auftrag=name, wortlaut=text, repo=repo, **order,
                         sha256=hashlib.sha256(text.encode()).hexdigest(),
                         ausgang=self._head(order))
            return name

    def assign(self, name, agent):
        with self._step() as state:
            order = self._order(name)
            entry = state.index["agenten"].get(agent)
            if entry is None:
                raise CoreError(f"Agent '{agent}' steht nicht im Index.")
            if entry["status"] != "aktiv":
                raise CoreError(f"Agent '{agent}' ist {entry['status']}.")
            if order["repo"] not in entry["repositories"]:
                raise CoreError(f"Agent '{agent}' ist für '{order['repo']}' nicht eingetragen.")
            self._record("zugewiesen", auftrag=name, agent=agent)

    def specify(self, name, criteria):
        if (not isinstance(criteria, list) or not criteria or len(set(map(str, criteria))) != len(criteria)
                or not all(isinstance(c, str) and c.strip() for c in criteria)):
            raise CoreError("Nötig ist eine Liste verschiedener, nicht leerer Abnahmekriterien.")
        with self._step():
            self._order(name, 0)
            self._record("spezifiziert", auftrag=name, kriterien=criteria)

    def implemented(self, name):
        """Der Kern liest den Commit selbst, statt einer Meldung zu glauben."""
        with self._step():
            order = self._order(name, 1)
            commit = self._head(order)
            if not self._is_work(order, commit):
                raise CoreError("Auf dem Arbeitszweig liegt kein neuer Commit.")
            self._record("umgesetzt", auftrag=name, commit=commit)
            return commit

    def tested(self, name, commit, passed, failed, source, phrase):
        """Bis zur Anbindung der Prüfstelle trägt nur ein Mensch Testnachweise ein."""
        _need(source, "Quelle des Nachweises")
        with self._step():
            self._human(phrase, "getestet")
            order = self._order(name, 2)
            self._same_commit(order, commit)
            if type(passed) is not int or type(failed) is not int or passed < 1 or failed != 0:
                raise CoreError("Nötig sind mindestens ein bestandener und kein fehlgeschlagener Test.")
            self._record("getestet", auftrag=name, commit=commit, bestanden=passed, quelle=source)

    def validated(self, name, commit, evidence, phrase):
        """evidence: Kriterium -> Beleg, für jedes Kriterium genau einer."""
        with self._step():
            self._human(phrase, "validiert")
            order = self._order(name, 3)
            self._same_commit(order, commit)
            if not isinstance(evidence, dict) or set(evidence) != set(order["kriterien"]):
                raise CoreError("Jedes Abnahmekriterium braucht genau einen Beleg.")
            for text in evidence.values():
                _need(text, "Beleg")
            self._record("validiert", auftrag=name, commit=commit, belege=evidence)

    def release(self, name, commit, phrase):
        """JA zu genau diesem Commit. Der Kern führt nichts zusammen und veröffentlicht nichts."""
        with self._step():
            self._human(phrase, "freigegeben")
            order = self._order(name, 4)
            self._same_commit(order, commit)
            self._record("freigegeben", auftrag=name, commit=commit)

    @staticmethod
    def _same_commit(order, commit):
        if commit != order["commit"]:
            raise CoreError(f"Der Nachweis gehört nicht zum aktuellen Commit {order['commit']}.")

    def end(self, name, result, reason):
        if result not in ENDS:
            raise CoreError(f"Endzustand muss {', '.join(ENDS)} sein.")
        with self._step() as state:
            order = state.orders.get(name)
            if order is None or order["ende"] or order["stufe"] == 5:
                raise CoreError(f"Auftrag '{name}' ist unbekannt oder schon abgeschlossen.")
            self._record("beendet", auftrag=name, zustand=result, grund=_need(reason, "Grund"))

    # Aktionen

    def request(self, agent, name, effect, target, branch="", environment="", content=""):
        """Entscheidet über eine Aktion: (Entscheidung, Grund, Kennung)."""
        action = dict(zip(FIELDS, (effect, target, branch, environment, content)))
        with self._step() as state:
            order = self._order(name)
            head = self._head(order)
            verdict, reason = decide(state.index, agent, order, action)
            if (verdict != "abgelehnt" and effect in WITH_PATH
                    and self._through_link(order, target, head)):
                verdict, reason = "abgelehnt", "Pfad führt über einen Symlink"
            if verdict == "abgelehnt":
                self._record("abgelehnt", auftrag=name, agent=agent, aktion=action, grund=reason)
                return verdict, reason, None
            # Das JA hängt an Aktion, Index und Stand: Ändert sich eines davon, verfällt es.
            token = digest([name, agent, action, head, digest(state.index)])
            pending = state.requests.get(token)
            if verdict == "ja" and not (pending and pending["ja"]):
                if not pending:
                    self._record("angefragt", kennung=token, auftrag=name, agent=agent, aktion=action)
                return verdict, reason, token
            self._record("erlaubt", kennung=token, auftrag=name, agent=agent, aktion=action)
            return "erlaubt", "JA liegt vor" if verdict == "ja" else reason, token

    def approve(self, token, phrase):
        with self._step() as state:
            self._human(phrase, "ja")
            pending = state.requests.get(token)
            if pending is None or pending["ja"]:
                raise CoreError("Zu dieser Kennung liegt keine offene Anfrage vor.")
            self._record("ja", kennung=token)
            return pending

    # Anhalten: jeder darf stoppen, nur ein Mensch darf fortsetzen

    def stop(self, reason):
        with self._step(while_stopped=True):
            self._record("stopp", grund=_need(reason, "Grund"))

    def resume(self, phrase):
        with self._step(while_stopped=True) as state:
            if state.stopped is None:
                raise CoreError("Es ist kein Stopp aktiv.")
            self._human(phrase, "fortgesetzt")
            self._record("fortgesetzt")

    # Lesen

    def status(self):
        with self._step(while_stopped=True) as state:
            for order in state.orders.values():
                if not order["ende"]:
                    try:
                        self._sync(order)
                    except CoreError as error:
                        order["hinweis"] = str(error)
            return state

    def verify(self, anchor=None):
        """Prüft das Protokoll und gibt den aktuellen Anker zurück."""
        with self.log.locked():
            entries = self.log.read(anchor)
            State(entries)
            return f"{len(entries)}:{entries[-1]['hash']}" if entries else None
