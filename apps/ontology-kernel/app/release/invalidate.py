"""Invalidate joint validation reports by exact recorded members."""

from __future__ import annotations

from uuid import UUID

from psycopg import Connection
from psycopg.rows import TupleRow


def validation_tables_ready(conn: Connection[TupleRow]) -> bool:
    return conn.execute("SELECT to_regclass('public.validation_member')").fetchone()[0] is not None


def invalidate_for_draft(conn: Connection[TupleRow], draft_id: UUID) -> None:
    if not validation_tables_ready(conn):
        return
    rows = conn.execute("""
        SELECT DISTINCT m.validation_id
        FROM validation_member m
        JOIN validation_run r ON r.id = m.validation_id
        WHERE m.draft_id = %s AND r.invalidated_at IS NULL
    """, (draft_id,)).fetchall()
    if not rows:
        return
    validation_ids = [row[0] for row in rows]
    conn.execute("""
        UPDATE validation_run SET invalidated_at = now()
        WHERE id = ANY(%s) AND invalidated_at IS NULL
    """, (validation_ids,))
    conn.execute("""
        UPDATE draft SET status = 'editing'
        WHERE id IN (
          SELECT draft_id FROM validation_member WHERE validation_id = ANY(%s)
        ) AND status IN ('validating', 'publishable')
    """, (validation_ids,))
