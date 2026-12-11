"""PostgreSQL decision log and approval queue. All SQL lives here."""
import os

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    message_id          TEXT        NOT NULL UNIQUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    request             JSONB       NOT NULL,
    belief              JSONB       NOT NULL,
    expected_costs      JSONB       NOT NULL,
    action              TEXT        NOT NULL CHECK (action IN ('approve', 'hold', 'reject')),
    assumptions_version TEXT        NOT NULL,
    status              TEXT        NOT NULL CHECK (status IN ('final', 'pending', 'reviewed')),
    reviewed_by         TEXT,
    review_action       TEXT CHECK (review_action IN ('approve', 'hold', 'reject')),
    review_note         TEXT,
    reviewed_at         TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS decisions_pending ON decisions (id) WHERE status = 'pending';
ALTER TABLE decisions ADD COLUMN IF NOT EXISTS extraction JSONB;
"""


def database_url():
    return os.environ.get(
        "DATABASE_URL", "postgresql://riskaware:riskaware@127.0.0.1:5433/riskaware"
    )


def connect():
    # `with connect() as db:` commits on success and rolls back on an exception.
    return psycopg.connect(database_url(), row_factory=dict_row, connect_timeout=3)


def init_schema():
    with connect() as db:
        db.execute(SCHEMA)


def by_message_id(message_id):
    with connect() as db:
        return db.execute(
            "SELECT * FROM decisions WHERE message_id = %s", (message_id,)
        ).fetchone()


def save(message_id, request, result, version, extraction=None):
    """Insert a decision once. Returns (row, created); a repeated message_id returns the old row."""
    with connect() as db:
        row = db.execute(
            """INSERT INTO decisions (message_id, request, belief, expected_costs, action,
                                      assumptions_version, status, extraction)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (message_id) DO NOTHING
               RETURNING *""",
            (message_id, Jsonb(request), Jsonb(result["belief"]),
             Jsonb(result["expected_costs"]), result["action"], version,
             "pending" if result["needs_human"] else "final",
             None if extraction is None else Jsonb(extraction)),
        ).fetchone()
        if row:
            return row, True
        row = db.execute("SELECT * FROM decisions WHERE message_id = %s", (message_id,)).fetchone()
        return row, False


def get(decision_id):
    with connect() as db:
        return db.execute("SELECT * FROM decisions WHERE id = %s", (decision_id,)).fetchone()


def recent(status=None, limit=50):
    with connect() as db:
        return db.execute(
            """SELECT * FROM decisions
               WHERE %(status)s::text IS NULL OR status = %(status)s
               ORDER BY id DESC LIMIT %(limit)s""",
            {"status": status, "limit": limit},
        ).fetchall()


def review(decision_id, reviewer, action, note):
    """Close a pending decision. The status check inside UPDATE stops two people reviewing it."""
    with connect() as db:
        return db.execute(
            """UPDATE decisions
               SET status = 'reviewed', reviewed_by = %s, review_action = %s,
                   review_note = %s, reviewed_at = now()
               WHERE id = %s AND status = 'pending'
               RETURNING *""",
            (reviewer, action, note, decision_id),
        ).fetchone()
