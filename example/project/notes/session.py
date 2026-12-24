"""Anmeldung und Sitzungen."""

SESSION_MINUTES = 30


def is_expired(last_seen, now):
    """Prüft, ob eine Sitzung abgelaufen ist (Zeiten in Sekunden)."""
    return now - last_seen >= SESSION_MINUTES * 60
