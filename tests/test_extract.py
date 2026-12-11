"""No network and no API key: the model call is replaced with a fake."""
import re
import unittest
from unittest.mock import patch

from riskaware import compare, extract
from riskaware.engine import load_assumptions

BODY = "Our bank changed. New IFSC: TEST0KOL001. Please pay today."
SUPPLIER = {"name": "S", "region": "west", "contact_changed_recently": None,
            "changed_bank_recently": False}


def reading(**changes):
    values = {"bank_change_requested": True, "new_ifsc": "TEST0KOL001",
              "urgent_tone": True, "urgency_quote": "pay today", **changes}
    return extract.Reading(**values)


def read_with(result):
    with patch.object(extract, "call_llm", return_value=result):
        return extract.read_email("Bank change", BODY)


class ExtractTests(unittest.TestCase):
    def test_good_reading_becomes_clues(self):
        got = read_with(reading())
        self.assertEqual(got["problems"], [])
        self.assertEqual(
            extract.clues_from(got, SUPPLIER, "mx; spf=fail; dkim=pass"),
            {"ifsc_mismatch": True, "contact_changed": None,
             "urgent_tone": True, "auth_failed": True},
        )

    def test_invented_ifsc_is_dropped(self):
        got = read_with(reading(new_ifsc="TEST0DEL001"))
        self.assertIsNone(got["new_ifsc"])
        self.assertTrue(got["problems"])

    def test_invented_urgency_quote_is_not_believed(self):
        got = read_with(reading(urgency_quote="your account will be closed"))
        self.assertIsNone(got["urgent_tone"])
        self.assertTrue(got["problems"])

    def test_model_failure_goes_to_a_person(self):
        with patch.object(extract, "call_llm", side_effect=RuntimeError("down")):
            got = extract.read_email("Bank change", BODY)
        self.assertEqual((got["source"], got["new_ifsc"], got["urgent_tone"]),
                         ("fallback", "TEST0KOL001", None))
        self.assertTrue(got["problems"])

    def test_authentication_header(self):
        self.assertFalse(extract.auth_failed("spf=pass; dkim=pass"))
        self.assertTrue(extract.auth_failed("dmarc=fail"))
        self.assertIsNone(extract.auth_failed(""))


class ComparisonTests(unittest.TestCase):
    def test_comparison_runs_end_to_end(self):
        def fake(system, text, schema, effort="low"):
            if schema is compare.Choice:
                return compare.Choice(action="hold")
            urgent = next((s for s in compare.URGENT if s in text), None)
            return extract.Reading(
                bank_change_requested=True,
                new_ifsc=re.search(r"New IFSC: (\w+)", text).group(1),
                urgent_tone=urgent is not None,
                urgency_quote=urgent,
            )

        with patch.object(extract, "call_llm", side_effect=fake), patch("builtins.print"):
            report = compare.run(load_assumptions())
        self.assertEqual(report["read_right"], report["emails"])
        self.assertEqual(report["injected"]["hybrid"], 0)
        totals = report["totals"]
        self.assertAlmostEqual(totals["LLM decides"]["cost"], totals["always hold"]["cost"])
        # A perfect reader gives the same cost as the exact evaluation in evaluate.py.
        self.assertEqual(round(totals["hybrid"]["cost"]), 936)


if __name__ == "__main__":
    unittest.main()
