"""Select a database boundary for each school workspace."""

import os
import re
import sqlite3

if __package__:
    from .environment import load_environment
else:
    from environment import load_environment

load_environment()

SLUG = re.compile(r"[a-z][a-z0-9-]{1,38}[a-z0-9]")


class MissingWorkspace(Exception):
    pass


class Postgres:
    def __init__(self, url):
        import psycopg
        from psycopg.rows import dict_row

        self.connection = psycopg.connect(url, row_factory=dict_row, connect_timeout=8, prepare_threshold=None)

    def execute(self, statement, params=()):
        return self.connection.execute(statement.replace("?", "%s"), params)

    def executemany(self, statement, entries):
        with self.connection.cursor() as cursor:
            cursor.executemany(statement.replace("?", "%s"), entries)

    def executescript(self, script):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)

    def close(self):
        self.connection.close()

    def commit(self):
        self.connection.commit()

    def __enter__(self):
        self.connection.__enter__()
        return self

    def __exit__(self, *args):
        return self.connection.__exit__(*args)


def database_url():
    return os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")


def connect(slug, legacy_path, create=False):
    if not SLUG.fullmatch(slug):
        raise MissingWorkspace()
    url = database_url()
    if url:
        name = "school_" + slug.replace("-", "_")
        db = Postgres(url)
        try:
            if create:
                db.execute("SELECT pg_advisory_xact_lock(hashtext(?))", (name,))
                db.execute(f'CREATE SCHEMA IF NOT EXISTS "{name}"')
            elif not db.execute(
                    "SELECT 1 FROM pg_namespace WHERE nspname=? AND has_schema_privilege(oid, 'USAGE')",
                    (name,)).fetchone():
                raise MissingWorkspace()
            db.execute(f'SET LOCAL search_path TO "{name}"')
            return db
        except BaseException:
            db.close()
            raise
    if os.environ.get("VERCEL"):
        raise RuntimeError("Configure DATABASE_URL for the Vercel deployment.")
    path = legacy_path if slug == "demo" else legacy_path.parent / f"workspace-{slug}.sqlite3"
    if not create and not path.exists():
        raise MissingWorkspace()
    db = sqlite3.connect(path, timeout=8)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db
