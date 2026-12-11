"""REST API. Run: uvicorn riskaware.api:app  (interactive docs at /docs)

Every data endpoint needs the header X-API-Key, matching the RISKAWARE_API_KEY variable.
If the variable is not set, those endpoints refuse everyone.
"""
import hashlib
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from . import store
from .engine import decide, load_assumptions
from .extract import clues_from, read_email

log = logging.getLogger("uvicorn.error")
CFG = load_assumptions()
# Stored with every decision, so you can tell which numbers produced it.
VERSION = hashlib.sha256(json.dumps(CFG, sort_keys=True).encode()).hexdigest()[:12]
Action = Literal["approve", "hold", "reject"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Clues(Strict):
    """true = seen, false = checked and not seen, omitted = not checked."""
    ifsc_mismatch: StrictBool | None = None
    contact_changed: StrictBool | None = None
    urgent_tone: StrictBool | None = None
    auth_failed: StrictBool | None = None
    logo_matches: StrictBool | None = None


class DecisionRequest(Strict):
    message_id: str = Field(min_length=1, max_length=200)
    supplier: str = Field(min_length=1, max_length=200)
    amount: float = Field(gt=0, allow_inf_nan=False, description="INR")
    recent_change: StrictBool = False
    clues: Clues = Clues()


class Supplier(Strict):
    """What our own records say about the supplier (not what the email claims)."""
    name: str = Field(min_length=1, max_length=200)
    region: Literal["north", "south", "east", "west"]
    contact_changed_recently: StrictBool | None = None
    changed_bank_recently: StrictBool = False


class EmailRequest(Strict):
    message_id: str = Field(min_length=1, max_length=200)
    supplier: Supplier
    amount: float = Field(gt=0, allow_inf_nan=False, description="INR")
    subject: str = Field(default="", max_length=500)
    body: str = Field(min_length=1, max_length=20000)
    authentication_results: str = Field(default="", max_length=2000)


class Review(Strict):
    reviewer: str = Field(min_length=1, max_length=100)
    action: Action
    note: str = Field(default="", max_length=1000)


@asynccontextmanager
async def lifespan(app):
    store.init_schema()
    yield


app = FastAPI(title="RiskAware", lifespan=lifespan)

key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_key(given: str | None = Security(key_header)):
    expected = os.environ.get("RISKAWARE_API_KEY")
    if not expected:
        raise HTTPException(503, "RISKAWARE_API_KEY is not set on the server")
    # compare_digest takes the same time however much of the key is right
    if not secrets.compare_digest((given or "").encode(), expected.encode()):
        raise HTTPException(401, "missing or wrong API key")


router = APIRouter(dependencies=[Depends(require_key)])


@app.exception_handler(psycopg.OperationalError)
def database_down(request: Request, exc: Exception):
    log.error("database unavailable: %s", exc)
    return JSONResponse({"detail": "database unavailable, try again"}, status_code=503)


@app.exception_handler(RequestValidationError)
def invalid_input(request: Request, exc: RequestValidationError):
    # Say what is wrong without echoing the input back.
    errors = [{"field": ".".join(map(str, e["loc"])), "problem": e["msg"]} for e in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/health")
def health():
    with store.connect() as db:
        db.execute("SELECT 1")
    return {"status": "ok", "assumptions_version": VERSION}


@router.post("/decisions", status_code=201)
def create_decision(body: DecisionRequest, response: Response):
    request = body.model_dump()
    result = decide(CFG, request["clues"], body.amount, body.recent_change)
    row, created = store.save(body.message_id, request, result, VERSION)
    if not created:
        if row["request"] != request:
            raise HTTPException(409, "message_id was already used for a different request")
        response.status_code = 200  # same request sent again: return the stored decision
    log.info("decision id=%s action=%s status=%s", row["id"], row["action"], row["status"])
    return row


@router.post("/emails", status_code=201)
def triage_email(body: EmailRequest, response: Response):
    """Read an email, then decide. The email text is sent to the Claude API."""
    request = body.model_dump()
    row, created = store.by_message_id(body.message_id), False
    if row is None:  # checked first, so a resent email does not pay for a second model call
        reading = read_email(body.subject, body.body)
        clues = clues_from(reading, request["supplier"], body.authentication_results)
        result = decide(CFG, clues, body.amount, body.supplier.changed_bank_recently)
        result["needs_human"] = result["needs_human"] or bool(reading["problems"])
        row, created = store.save(
            body.message_id, request, result, VERSION, {**reading, "clues": clues}
        )
    if not created:
        if row["request"] != request:
            raise HTTPException(409, "message_id was already used for a different request")
        response.status_code = 200
    log.info("email id=%s action=%s status=%s", row["id"], row["action"], row["status"])
    return row


@router.get("/decisions")
def list_decisions(
    status: Literal["final", "pending", "reviewed"] | None = None,
    limit: int = Query(50, ge=1, le=200),
):
    return store.recent(status, limit)


@router.get("/decisions/{decision_id}")
def read_decision(decision_id: int):
    row = store.get(decision_id)
    if not row:
        raise HTTPException(404, "decision not found")
    return row


@router.post("/decisions/{decision_id}/review")
def review_decision(decision_id: int, body: Review):
    row = store.review(decision_id, body.reviewer, body.action, body.note)
    if row:
        return row
    if not store.get(decision_id):
        raise HTTPException(404, "decision not found")
    raise HTTPException(409, "decision is not waiting for review")


@router.get("/assumptions")
def read_assumptions():
    return {"version": VERSION, "values": CFG}


app.include_router(router)

# The built dashboard, if present. Mounted last so it never hides an API route.
DASHBOARD = Path(__file__).resolve().parent.parent / "web" / "dist"
if DASHBOARD.is_dir():
    app.mount("/", StaticFiles(directory=DASHBOARD, html=True), name="dashboard")
