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

## Tests

    python3 -m unittest discover -s tests

Auf GitHub laufen die Tests bei jedem Pull Request und jeder Änderung an `main`
mit Python 3.10 bis 3.14.

## Lizenz

MIT, siehe [LICENSE](LICENSE).
