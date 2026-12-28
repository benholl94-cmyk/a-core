# a.CORE (Prototyp)

a.CORE prüft, ob Aussagen über Quellcode belegt sind, und erzeugt daraus einen
Onboarding-Entwurf und eine Lückenliste. Benötigt werden Python ab 3.10 und Git.

## Vorführung

    python3 demo.py

Die Ergebnisse liegen danach in `out/`, ein Ordner je Lauf.

## Eigenes Repository

    python3 -m a_core --repo PFAD --concept konzept.json --rights rechte.json --out out/eigen

| Option | Wirkung |
| --- | --- |
| `--commit` | Stand, der gelesen wird (Standard: `HEAD`) |
| `--rights` | Bestätigung der Nutzungsrechte, ohne sie bricht der Lauf ab |
| `--approvals` | Freigabedatei |
| `--exclude` | Ordner oder Datei nicht auswerten, z. B. `--exclude tests`; mehrfach möglich |
| `--with-code` | Belegten Code im Entwurf abdrucken, z. B. für die fachliche Prüfung |
| `--strict` | Exit-Code 1, sobald Lücken bestehen |

Pfade für `--exclude` gelten ab der Wurzel des Repositorys. Ausgeschlossene Pfade
stehen in der Lückenliste; ein Pfad ohne Treffer ist ein Fehler. Lizenzdateien werden
auch in ausgeschlossenen Ordnern berücksichtigt.

a.CORE auf den eigenen Code anwenden:

    python3 -m a_core --repo . --concept docs/konzept.json --rights rechte.json \
        --exclude tests --exclude example --out out/eigen

## Nutzungsrechte

Vor jedem Lauf muss ein Mensch bestätigt haben, dass der Code verarbeitet werden
darf. Ein Aufruf ohne `--rights` nennt die gefundenen Lizenzdateien und gibt eine
Vorlage aus:

    {"basis": "MIT-Lizenz", "by": "Name", "date": "2026-12-24", "fingerprint": "..."}

Die Bestätigung gilt nur für dieses Repository. Sie verfällt, sobald eine Lizenzdatei
hinzukommt, wegfällt oder geändert wird. Name und Grundlage stehen im Entwurf.

## Konzept

Ein Beispiel steht in `example/concept.json`. Pflicht sind `concept` und `statement`.

| Feld | Wirkung |
| --- | --- |
| `symbols` | Namen im Code, z. B. `Store.save` oder `notes/store.py:Store.save` |
| `expect` | Erwarteter Wert einer Konstante; bei Abweichung entsteht eine Lücke |
| `keywords` | Stichwortsuche in Namen und Beschreibungen, nur ohne `symbols` und `expect` |
| `goal` | Lernziel |

## Freigabe

a.CORE gibt nichts selbst frei. Nach fachlicher Prüfung trägt ein Mensch den
`fingerprint` aus `eintraege.json` in die Freigabedatei ein:

    {"Sitzung": {"by": "Name", "fingerprint": "..."}}

Ändern sich Aussage, Lernziel oder belegter Code, verfällt die Freigabe.

## Grenzen

- Nur Python-Dateien werden ausgewertet, andere erscheinen in der Lückenliste.
- Konstanten in Blöcken wie `if` oder `try` werden gefunden, ihr Wert gilt aber
  nicht als bekannt und lässt sich nicht mit `expect` bestätigen.
- Ein Beleg zeigt, dass die Codestelle existiert, nicht dass die Aussage stimmt.
  Automatisch verglichen werden nur Werte aus `expect`.
- Die Freigabe überwacht nur die belegten Zeilen, nicht den davon aufgerufenen Code.
- Die Erkennung von Zugangsdaten nutzt wenige Muster und ersetzt keinen Secret-Scanner.
- Freigabe- und Rechtedatei sind nicht gegen Manipulation geschützt.
- Lizenzen werden nicht rechtlich bewertet, Lizenzhinweise nur im Quelltext nicht erkannt.

## Governance-Kern (Stufe 1)

Das Paket `governance` entscheidet, was Coder-Agenten dürfen, und führt jeden Auftrag
vom Wortlaut bis zur Freigabe. Es läuft unter macOS und Linux, ohne Fremdpakete. Noch
ist kein Agent angebunden, und der Kern führt selbst nichts aus.

    python3 -m governance --daten ~/governance-daten einrichten
    python3 -m governance --daten ~/governance-daten index governance/agenten.json
    python3 -m governance --daten ~/governance-daten annehmen "Wortlaut" \
        --repo a-core --pfad . --zweig ARBEITSZWEIG
    python3 -m governance --daten ~/governance-daten status

Alle Befehle zeigt `python3 -m governance --help`.

| Stufe | Zustand | Nötig |
| --- | --- | --- |
| 0 | ANGENOMMEN | Wortlaut, mit Prüfsumme gespeichert |
| 1 | DOCUMENTED | Abnahmekriterien |
| 2 | IMPLEMENTED | Neuer Commit, den der Kern selbst einliest |
| 3 | TESTED | Testnachweis zu diesem Commit |
| 4 | VALIDATED | Ein Beleg je Abnahmekriterium |
| 5 | RELEASED | JA zu diesem Commit |

Ein neuer Commit setzt den Auftrag auf Stufe 2 zurück. Ein JA gilt für genau eine
Ausführung und verfällt mit einem neuen Commit oder Index.

- **Agenten:** Im mitgelieferten Index ist kein Agent aktiv. Eine Änderung an
  `agenten.json` wirkt erst, wenn sie mit dem Kennwort aktiviert wird.
- **Rechte:** Was keine Regel erlaubt, wird abgelehnt. Senden, Löschen, Veröffentlichen,
  Geld und Verträge brauchen immer ein JA. Befehle brauchen es auch in der
  Testumgebung, bis `befehle_in_testumgebung_ohne_ja` eingeschaltet ist.
- **Geschützte Ordner:** Der mitgelieferte Index sperrt Änderungen an `governance`,
  `a_core`, `tests`, `waechter` und `.github` für alle Agenten. Lesen bleibt erlaubt.
- **Kennwort:** Index, Stufen 3 bis 5, JA und das Aufheben eines Stopps verlangen es.
  Stoppen darf jeder.
- **Protokoll:** `pruefen` erkennt geänderte und entfernte Zeilen und gibt einen Anker
  aus. Außerhalb des Datenordners aufbewahrt, deckt er mit `pruefen --anker` auch ein
  vollständig neu geschriebenes Protokoll auf.

### Standards neu prüfen

    python3 -m governance.standards --zweigschutz benholl94-cmyk/a-core

`governance/standards.json` ordnet jedem Standard seine Tests zu. Der Befehl führt alle
neu aus und vergleicht den Schutz des Hauptzweigs mit `governance/zweigschutz.json`.
Frühere Ergebnisse zählen nicht. Fehlt ein Nachweis, heißt der Standard UNVOLLSTÄNDIG
oder VERLETZT, nie BESTANDEN. GitHub wiederholt die Prüfung bei jeder Änderung am
Hauptzweig und jeden Montag. Verlangt sind die Tests aller Python-Versionen und der
CI-Wächter.
Ausnahmen vom Zweigschutz zeigt GitHub nur Konten mit Schreibrecht: Der automatische Lauf
meldet den Schutz deshalb höchstens als UNVOLLSTÄNDIG.

Grenzen dieser Stufe:

- Der Kern wirkt nur, wenn Agenten keinen eigenen Zugang zum Repository haben und der
  Hauptzweig geschützt ist.
- Die Kennung eines Agenten wird noch nicht geprüft: Wer den Befehl aufruft, kann eine
  fremde Kennung angeben.
- Testnachweise trägt ein Mensch ein. Der Kern prüft Commit und Ergebnis, aber nicht
  die Quelle. Die Anbindung der GitHub-Tests folgt in Stufe 2.
- Zeit-, Runden- und Kostengrenzen stehen im Index, werden aber erst mit dem ersten
  Agenten durchgesetzt.
- Freigegebene Befehle werden nicht auf ihren Inhalt untersucht.
- Symlinks erkennt der Kern im Commit und unter `--pfad`. Arbeitet ein Agent in einer
  anderen Kopie, sieht der Kern dort neu angelegte Symlinks erst nach dem Commit.
- Ob der Name aus `--repo` zum Ordner aus `--pfad` gehört, prüft der Kern nicht.

## CI-Wächter

Der Ordner `waechter` prüft den Supervisor-Agenten bei jeder Änderung und täglich um
04:17 UTC. Der Wächter liest, prüft und berichtet; er gibt nichts frei.

    python3 waechter/test_waechter.py
    python3 waechter/waechter.py --supervisor waechter/supervisor_agent.py

| Urteil | Ende-Code | Bedeutung |
| --- | --- | --- |
| BESTANDEN | 0 | Alles geprüft, kein Fehler |
| FEHLER | 1 | Mindestens eine Prüfung ist fehlgeschlagen |
| UNVOLLSTÄNDIG | 2 | Etwas wurde nicht geprüft |

Das Bug-Register liegt bewusst nicht im Repository, weil es private Einträge enthält.
Auf GitHub lautet das Urteil deshalb höchstens UNVOLLSTÄNDIG, mit einer Warnung am
Lauf. Lokal kommt das Register mit `--register DATEI.xlsx` hinzu.

Die Anthropic-API ist in den Prüfungen nachgebildet. Ein Lauf mit echtem Schlüssel,
die Validierung und die Freigabe des Supervisors stehen aus.

## Tests

    python3 -m unittest discover -s tests

Auf GitHub laufen die Tests bei jedem Pull Request und jeder Änderung an `main`
mit Python 3.10 bis 3.14.

## Lizenz

MIT, siehe [LICENSE](LICENSE).
