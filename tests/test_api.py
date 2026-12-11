"""API tests against a real PostgreSQL, in a separate database so real data is never touched."""
import os
import unittest
from unittest.mock import patch

import psycopg
from fastapi.testclient import TestClient

from riskaware import extract

ADMIN_URL = "postgresql://riskaware:riskaware@127.0.0.1:5433/riskaware"
TEST_URL = "postgresql://riskaware:riskaware@127.0.0.1:5433/riskaware_test"

try:
    with psycopg.connect(ADMIN_URL, autocommit=True, connect_timeout=2) as admin:
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname='riskaware_test'").fetchone():
            admin.execute("CREATE DATABASE riskaware_test")
    DATABASE_UP = True
except psycopg.OperationalError:
    DATABASE_UP = False

from riskaware.api import app  # noqa: E402

RISKY = {
    "message_id": "m-1", "supplier": "Test Supplier", "amount": 500000,
    "clues": {"ifsc_mismatch": True, "auth_failed": True},
}
PLAIN = {"message_id": "m-2", "supplier": "Test Supplier", "amount": 500000}


@unittest.skipUnless(DATABASE_UP, "PostgreSQL is not running (docker compose up -d)")
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.old_url = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = TEST_URL
        key = patch.dict(os.environ, {"RISKAWARE_API_KEY": "test-key"})
        key.start()
        self.addCleanup(key.stop)
        self.client = TestClient(app, headers={"X-API-Key": "test-key"})
        self.client.__enter__()  # runs startup, which creates the table
        with psycopg.connect(TEST_URL) as db:
            db.execute("TRUNCATE decisions")

    def tearDown(self):
        self.client.__exit__(None, None, None)
        if self.old_url is None:
            del os.environ["DATABASE_URL"]
        else:
            os.environ["DATABASE_URL"] = self.old_url

    def post(self, body):
        return self.client.post("/decisions", json=body)

    def test_decision_is_stored_and_readable(self):
        created = self.post(PLAIN)
        self.assertEqual(created.status_code, 201)
        self.assertEqual((created.json()["action"], created.json()["status"]), ("hold", "final"))
        stored = self.client.get(f"/decisions/{created.json()['id']}").json()
        self.assertEqual(stored["belief"], created.json()["belief"])

    def test_same_message_twice_is_stored_once(self):
        first, second = self.post(PLAIN), self.post(PLAIN)
        self.assertEqual((second.status_code, second.json()["id"]), (200, first.json()["id"]))
        self.assertEqual(len(self.client.get("/decisions").json()), 1)
        self.assertEqual(self.post({**PLAIN, "amount": 1}).status_code, 409)

    def test_reject_waits_for_one_human_review(self):
        decision = self.post(RISKY).json()
        self.assertEqual((decision["action"], decision["status"]), ("reject", "pending"))
        self.assertEqual(len(self.client.get("/decisions?status=pending").json()), 1)

        url = f"/decisions/{decision['id']}/review"
        review = {"reviewer": "tester", "action": "hold", "note": "call first"}
        done = self.client.post(url, json=review)
        self.assertEqual((done.status_code, done.json()["review_action"]), (200, "hold"))
        self.assertEqual(done.json()["action"], "reject")  # the original is kept
        self.assertEqual(self.client.post(url, json=review).status_code, 409)
        self.assertEqual(self.client.post("/decisions/999999/review", json=review).status_code, 404)

    def test_bad_input_is_refused(self):
        for bad in (
            {**PLAIN, "amount": -1},
            {**PLAIN, "clues": {"made_up": True}},
            {**PLAIN, "clues": {"auth_failed": "yes"}},
            {**PLAIN, "message_id": "  "},
        ):
            self.assertEqual(self.post(bad).status_code, 422, bad)
        not_a_number = self.client.post(
            "/decisions", content='{"message_id":"x","supplier":"s","amount":NaN}',
            headers={"content-type": "application/json"},
        )
        self.assertEqual(not_a_number.status_code, 422)

    def test_email_is_read_once_and_stored_with_its_reading(self):
        email = {
            "message_id": "e-1", "amount": 500000,
            "supplier": {"name": "Test Supplier", "region": "west"},
            "body": "New IFSC: TEST0KOL001. Pay today.",
            "authentication_results": "spf=pass",
        }
        answer = extract.Reading(
            bank_change_requested=True, new_ifsc="TEST0KOL001",
            urgent_tone=True, urgency_quote="Pay today",
        )
        with patch.object(extract, "call_llm", return_value=answer) as model:
            first = self.client.post("/emails", json=email)
            second = self.client.post("/emails", json=email)
        self.assertEqual((first.status_code, second.status_code, model.call_count), (201, 200, 1))
        self.assertTrue(first.json()["extraction"]["clues"]["ifsc_mismatch"])

    def test_unreadable_email_waits_for_a_person(self):
        email = {"message_id": "e-2", "amount": 1000, "body": "hello",
                 "supplier": {"name": "Test Supplier", "region": "west"}}
        with patch.object(extract, "call_llm", side_effect=RuntimeError("down")):
            result = self.client.post("/emails", json=email)
        self.assertEqual((result.status_code, result.json()["status"]), (201, "pending"))

    def test_wrong_or_missing_key_is_refused(self):
        for headers in ({"X-API-Key": "wrong"}, {"X-API-Key": ""}):
            self.assertEqual(self.client.get("/decisions", headers=headers).status_code, 401)
        self.assertEqual(self.client.get("/health", headers={"X-API-Key": ""}).status_code, 200)
        os.environ["RISKAWARE_API_KEY"] = ""
        self.assertEqual(self.client.get("/decisions").status_code, 503)

    def test_database_failure_returns_503(self):
        os.environ["DATABASE_URL"] = "postgresql://riskaware:riskaware@127.0.0.1:1/none"
        self.assertEqual(self.post(PLAIN).status_code, 503)


if __name__ == "__main__":
    unittest.main()
