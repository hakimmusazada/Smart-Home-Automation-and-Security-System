import os
import sqlite3
from typing import List, Tuple, Optional
import numpy as np
from datetime import datetime, timezone
from config import DATABASE_DIR, DB_PATH


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def ensure_db():
    os.makedirs(DATABASE_DIR, exist_ok=True)
    conn = connect()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS people (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL COLLATE NOCASE,
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS face_embeddings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER NOT NULL,
            embedding BLOB NOT NULL,
            embedding_dim INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(person_id) REFERENCES people(id)
        )
        """
    )
    cur.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_people_name_nocase "
        "ON people(name COLLATE NOCASE)"
    )

    conn.commit()
    conn.close()


def add_person(name: str, enabled: int = 1) -> int:
    ensure_db()
    name = name.strip()
    if not name:
        raise ValueError("Person name cannot be empty")
    conn = connect()
    cur = conn.cursor()
    existing = cur.execute(
        "SELECT id FROM people WHERE name = ? COLLATE NOCASE",
        (name,),
    ).fetchone()
    if existing:
        conn.close()
        raise ValueError(f"A person named '{name}' already exists")
    cur.execute(
        "INSERT INTO people (name, enabled, created_at) VALUES (?, ?, ?)",
        (name, enabled, utc_now()),
    )
    pid = cur.lastrowid
    conn.commit()
    conn.close()
    return pid


def get_person_by_name(name: str) -> Optional[Tuple[int, str, int, str]]:
    ensure_db()
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT id, name, enabled, created_at FROM people WHERE name = ? COLLATE NOCASE", (name,))
    row = cur.fetchone()
    conn.close()
    return row


def add_embedding(person_id: int, embedding: np.ndarray) -> int:
    """Store embedding as float32 BLOB."""
    ensure_db()
    if not isinstance(embedding, np.ndarray):
        raise TypeError("embedding must be a numpy array")
    embedding = np.asarray(embedding, dtype=np.float32).reshape(-1)
    if embedding.size == 0:
        raise ValueError("embedding cannot be empty")
    if not np.isfinite(embedding).all():
        raise ValueError("embedding contains non-finite values")
    norm = np.linalg.norm(embedding)
    if norm > 0:
        embedding = embedding / norm
    b = embedding.tobytes()
    dim = int(embedding.shape[0])
    conn = connect()
    cur = conn.cursor()
    if not cur.execute("SELECT 1 FROM people WHERE id = ?", (person_id,)).fetchone():
        conn.close()
        raise ValueError(f"Person id {person_id} does not exist")
    cur.execute(
        "INSERT INTO face_embeddings (person_id, embedding, embedding_dim, created_at) VALUES (?, ?, ?, ?)",
        (person_id, sqlite3.Binary(b), dim, utc_now()),
    )
    eid = cur.lastrowid
    conn.commit()
    conn.close()
    return eid


def get_embeddings_for_person(person_id: int) -> List[np.ndarray]:
    ensure_db()
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT embedding, embedding_dim FROM face_embeddings WHERE person_id = ?", (person_id,))
    rows = cur.fetchall()
    conn.close()
    embeddings = []
    for blob, dim in rows:
        arr = np.frombuffer(blob, dtype=np.float32)
        if arr.size != dim:
            continue
        if not np.isfinite(arr).all():
            continue
        embeddings.append(arr)
    return embeddings


def get_all_people():
    ensure_db()
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT id, name, enabled, created_at FROM people")
    rows = cur.fetchall()
    conn.close()
    return rows


def delete_person_by_name(name: str) -> bool:
    """Delete a person and their embeddings by name. Returns True if deleted."""
    ensure_db()
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT id FROM people WHERE name = ? COLLATE NOCASE", (name,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return False
    pid = row[0]
    cur.execute("DELETE FROM face_embeddings WHERE person_id = ?", (pid,))
    cur.execute("DELETE FROM people WHERE id = ?", (pid,))
    conn.commit()
    conn.close()
    return True
