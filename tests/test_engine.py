import copy
import unittest

from riskaware.engine import decide, load_assumptions, posterior, prior
from riskaware.evaluate import POLICIES, score

CFG = load_assumptions()


class BeliefTests(unittest.TestCase):
    def test_no_clues_gives_the_prior(self):
        for state, p in posterior(CFG, {}).items():
            self.assertAlmostEqual(p, CFG["priors"][state])

    def test_hand_worked_update(self):
        # ifsc mismatch: genuine .97*.03=.0291, spoofed .02*.5=.01, compromised .01*.5=.005
        belief = posterior(CFG, {"ifsc_mismatch": True})
        self.assertAlmostEqual(belief["genuine"], 0.0291 / 0.0441)
        self.assertAlmostEqual(sum(belief.values()), 1)

    def test_uninformative_clue_changes_nothing(self):
        for state, p in posterior(CFG, {"logo_matches": True}).items():
            self.assertAlmostEqual(p, CFG["priors"][state])

    def test_unchecked_clue_is_ignored(self):
        self.assertEqual(posterior(CFG, {"auth_failed": None}), posterior(CFG, {}))

    def test_recent_change_raises_fraud_prior(self):
        self.assertAlmostEqual(prior(CFG, recent_change=True)["genuine"], 0.91)

    def test_bad_input_is_refused(self):
        with self.assertRaises(ValueError):
            posterior(CFG, {"nonsense": True})
        with self.assertRaises(ValueError):
            decide(CFG, {}, amount=-5)
        broken = copy.deepcopy(CFG)
        broken["priors"]["genuine"] = 0.5
        with self.assertRaises(ValueError):
            prior(broken)


class DecisionTests(unittest.TestCase):
    def test_strong_evidence_rejects_and_asks_a_human(self):
        result = decide(CFG, {"ifsc_mismatch": True, "auth_failed": True}, 500_000)
        self.assertEqual(result["action"], "reject")
        self.assertTrue(result["needs_human"])

    def test_likely_genuine_can_still_be_held(self):
        result = decide(CFG, {}, 500_000)
        self.assertGreater(result["belief"]["genuine"], 0.9)
        self.assertEqual(result["action"], "hold")

    def test_tiny_payment_is_approved(self):
        self.assertEqual(decide(CFG, {}, 1_000)["action"], "approve")

    def test_agent_is_cheapest_when_its_assumptions_are_true(self):
        costs = {name: score(p, CFG, CFG, 500_000)["cost"] for name, p in POLICIES.items()}
        self.assertEqual(min(costs, key=costs.get), "agent")


if __name__ == "__main__":
    unittest.main()
