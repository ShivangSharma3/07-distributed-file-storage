import sqlite3
import time
from contextlib import contextmanager
from uuid import uuid4

from fastapi import HTTPException

from .chunks import Manifest


class Catalog:
    def __init__(self, path):
        self.path = path
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS files(
                  id TEXT PRIMARY KEY, owner TEXT, name TEXT, manifest TEXT,
                  version INTEGER, created INTEGER, UNIQUE(owner,name,version));
                CREATE INDEX IF NOT EXISTS lookup ON files(owner,name);
                CREATE TABLE IF NOT EXISTS parts(
                  owner TEXT, hash TEXT, size INTEGER, PRIMARY KEY(owner,hash));
                CREATE TABLE IF NOT EXISTS shares(
                  token TEXT PRIMARY KEY, file TEXT, expires INTEGER);
            """)

    @contextmanager
    def db(self):
        with_connection = sqlite3.connect(self.path)
        with_connection.row_factory = sqlite3.Row
        try:
            with with_connection:
                yield with_connection
        finally:
            with_connection.close()

    def missing(self, owner, manifest):
        with self.db() as db:
            return [i for i, key in enumerate(manifest.hashes)
                    if not db.execute("SELECT 1 FROM parts WHERE owner=? AND hash=? AND size=?",
                                      (owner, key, manifest.length(i))).fetchone()]

    def begin(self, owner, manifest):
        payload = manifest.model_dump_json()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id FROM files WHERE owner=? AND manifest=? AND version IS NULL",
                             (owner, payload)).fetchone()
            job = row["id"] if row else uuid4().hex
            if not row:
                db.execute("INSERT INTO files VALUES(?,?,?,?,NULL,NULL)",
                           (job, owner, manifest.name, payload))
        return {"id": job, "missing": self.missing(owner, manifest)}

    def file(self, owner, job, published=True):
        with self.db() as db:
            row = db.execute("SELECT * FROM files WHERE owner=? AND id=?", (owner, job)).fetchone()
        if not row or (published and row["version"] is None):
            raise HTTPException(404, "File unavailable")
        return Manifest.model_validate_json(row["manifest"])

    def commit(self, owner, job):
        manifest = self.file(owner, job, False)
        if self.missing(owner, manifest):
            raise HTTPException(409, "Upload incomplete")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("SELECT version FROM files WHERE id=?", (job,)).fetchone()[0]
            if version is None:
                version = db.execute("SELECT COALESCE(MAX(version),0)+1 FROM files WHERE owner=? AND name=?",
                                     (owner, manifest.name)).fetchone()[0]
                db.execute("UPDATE files SET version=?,created=? WHERE id=?", (version, int(time.time()), job))
        return {"version": version, "id": job}

    def listing(self, owner):
        with self.db() as db:
            rows = db.execute("SELECT * FROM files WHERE owner=? ORDER BY rowid DESC", (owner,)).fetchall()
            size = db.execute("SELECT COALESCE(SUM(size),0) FROM parts WHERE owner=?", (owner,)).fetchone()[0]
        files = []
        for row in rows:
            m = Manifest.model_validate_json(row["manifest"])
            files.append(dict(id=row["id"], name=m.name, size=m.size, version=row["version"],
                              created=row["created"], chunks=len(m.hashes)))
        return {"files": files, "unique_bytes": size}
