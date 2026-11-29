"""The fridge list: a small SQLite table of item names."""

import sqlite3
from contextlib import closing
from pathlib import Path


def normalise(item: str) -> str:
    """'  Red  Pepper ' -> 'red pepper' so the same item is never stored twice."""
    return " ".join(item.split()).lower()


class PantryStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS pantry (name TEXT PRIMARY KEY)")

    def _connect(self):
        # A fresh connection per operation, closed straight after, so the file
        # is never left locked (matters on Windows and for the MCP server).
        return _Connection(self.db_path)

    def add(self, items: list[str]) -> list[str]:
        """Add items; return the names that were actually new."""
        added = []
        with self._connect() as conn:
            for name in (normalise(i) for i in items):
                if not name or name in added:
                    continue
                cur = conn.execute("INSERT OR IGNORE INTO pantry (name) VALUES (?)", (name,))
                if cur.rowcount:
                    added.append(name)
        return added

    def remove(self, item: str) -> bool:
        """Remove an item; False if it wasn't on the list."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM pantry WHERE name = ?", (normalise(item),))
            return cur.rowcount > 0

    def list_items(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT name FROM pantry ORDER BY name").fetchall()
        return [name for (name,) in rows]


class _Connection:
    """Open, commit on success, always close."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self) -> sqlite3.Connection:
        self.conn = sqlite3.connect(self.path)
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        with closing(self.conn):
            if exc_type is None:
                self.conn.commit()
