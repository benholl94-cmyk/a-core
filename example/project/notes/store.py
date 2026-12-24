"""Ablage der Notizen im Arbeitsspeicher."""

MAX_LENGTH = 280


class Store:
    def __init__(self):
        self._notes = []

    def save(self, text):
        """Speichert eine Notiz und gibt ihre Nummer zurück."""
        if len(text) > MAX_LENGTH:
            raise ValueError("Notiz ist zu lang")
        self._notes.append(text)
        return len(self._notes)

    def search(self, word):
        """Suche: liefert alle Notizen, die das Wort enthalten."""
        return [n for n in self._notes if word.lower() in n.lower()]
