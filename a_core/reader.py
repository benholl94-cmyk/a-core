"""Schritt 1, Einlesen: Repository + Commit -> Liste der Codestellen.

Gelesen wird der Commit, nicht das Arbeitsverzeichnis. Der Code wird nie ausgeführt.
"""
import ast
import subprocess
from dataclasses import dataclass, field


class ReadError(Exception):
    pass


@dataclass(frozen=True)
class Symbol:
    file: str
    name: str  # z. B. "Store.save"
    start: int
    end: int
    doc: str = ""
    has_value: bool = False
    value: object = None  # nur bei Konstanten mit Literalwert


@dataclass
class Source:
    commit: str
    files: dict = field(default_factory=dict)  # Pfad -> Zeilen
    symbols: list = field(default_factory=list)
    unreadable: list = field(default_factory=list)  # (Pfad, Grund)
    skipped: list = field(default_factory=list)  # nicht unterstützte Dateitypen
    excluded: dict = field(default_factory=dict)  # ausgeschlossener Pfad -> Anzahl Dateien


def git(repo, *args):
    run = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if run.returncode:
        raise ReadError(run.stderr.decode(errors="replace").strip())
    return run.stdout


def _blocks(node):
    """Anweisungslisten in if, try, with, for, while und match, in Quelltextreihenfolge."""
    yield getattr(node, "body", [])
    for part in [*getattr(node, "handlers", []), *getattr(node, "cases", [])]:
        yield part.body
    yield getattr(node, "orelse", [])
    yield getattr(node, "finalbody", [])


def _symbols(path, body, prefix="", conditional=False):
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            name = prefix + node.name
            yield Symbol(path, name, start, node.end_lineno, ast.get_docstring(node) or "")
            if isinstance(node, ast.ClassDef):
                yield from _symbols(path, node.body, name + ".", conditional)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            try:
                known, value = not conditional, ast.literal_eval(node.value)
            except (ValueError, TypeError, SyntaxError):
                known, value = False, None
            for target in targets:
                if isinstance(target, ast.Name):
                    yield Symbol(path, prefix + target.id, node.lineno, node.end_lineno,
                                 has_value=known, value=value)
        elif isinstance(node, ast.stmt):
            # Ob ein Block läuft, ist offen: Werte darin gelten nicht als bekannt.
            for block in _blocks(node):
                yield from _symbols(path, block, prefix, conditional=True)


def resolve(repo, commit):
    return git(repo, "rev-parse", "--verify", "--end-of-options", commit + "^{commit}").decode().strip()


def tree(repo, commit):
    """Alle Dateien des Commits als (Modus, Pfad, Blob)."""
    for entry in git(repo, "ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            mode, _, blob = meta.decode().split()
            yield mode, path.decode(errors="replace"), blob


def read(repo, commit="HEAD", exclude=()):
    """exclude: Ordner oder Dateien, als Pfad ab der Wurzel des Repositorys."""
    source = Source(resolve(repo, commit))
    source.excluded = {item.removeprefix("./").rstrip("/"): 0 for item in exclude}
    for mode, path, blob in tree(repo, source.commit):
        hits = [e for e in source.excluded if path == e or path.startswith(e + "/")]
        for hit in hits:
            source.excluded[hit] += 1
        if hits:
            continue
        if mode not in ("100644", "100755") or not path.endswith(".py"):
            source.skipped.append(path)
            continue
        try:
            text = git(repo, "cat-file", "blob", blob).decode("utf-8")
            symbols = list(_symbols(path, ast.parse(text).body))
        except (UnicodeDecodeError, SyntaxError, ValueError, RecursionError) as error:
            source.unreadable.append((path, f"{type(error).__name__}: {error}"))
            continue
        # Nur an \n trennen, damit die Zählung zu den Zeilennummern von ast passt.
        source.files[path] = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        source.symbols.extend(symbols)
    # Ein Tippfehler soll nicht unbemerkt dazu führen, dass nichts ausgeschlossen wird.
    unused = [item for item, count in source.excluded.items() if not count]
    if unused:
        raise ReadError(f"Ausgeschlossener Pfad nicht gefunden: {', '.join(map(repr, unused))}")
    return source
