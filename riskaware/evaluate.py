"""Compare the agent with simple policies. Run: python -m riskaware.evaluate

Every (true state, clue pattern) pair is enumerated and weighted by its probability, so the
results are exact and repeatable. The agent decides with its own assumptions (`agent_cfg`);
costs are scored in the `world`, which can differ from them.
"""
import copy
from itertools import product

from .engine import STATES, action_costs, decide, load_assumptions, posterior

CLUES = ("ifsc_mismatch", "contact_changed", "urgent_tone", "auth_failed")


def agent_policy(cfg, clues, amount):
    return decide(cfg, clues, amount)["action"]


def always_hold(cfg, clues, amount):
    return "hold"


def always_approve(cfg, clues, amount):
    return "approve"


def most_likely_state(cfg, clues, amount):
    """Acts on the single most probable state and ignores costs."""
    belief = posterior(cfg, clues)
    return "approve" if max(belief, key=belief.get) == "genuine" else "reject"


POLICIES = {
    "agent": agent_policy,
    "always hold": always_hold,
    "always approve": always_approve,
    "most likely state": most_likely_state,
}


def score(policy, agent_cfg, world, amount):
    cost = genuine_rejected = fraud_approved = 0.0
    for state in STATES:
        for pattern in product((True, False), repeat=len(CLUES)):
            weight = world["priors"][state]
            for name, seen in zip(CLUES, pattern):
                p = world["likelihoods"][name][state]
                weight *= p if seen else 1 - p
            action = policy(agent_cfg, dict(zip(CLUES, pattern)), amount)
            cost += weight * action_costs(world, state, amount)[action]
            if state == "genuine" and action == "reject":
                genuine_rejected += weight
            if state != "genuine" and action == "approve":
                fraud_approved += weight
    fraud = 1 - world["priors"]["genuine"]
    return {
        "cost": cost,
        "genuine_rejected": genuine_rejected / world["priors"]["genuine"],
        "fraud_approved": fraud_approved / fraud,
    }


def with_fraud_rate(cfg, rate):
    """Copy of the world with a different total fraud share, same spoofed:compromised ratio."""
    world = copy.deepcopy(cfg)
    p = world["priors"]
    scale = rate / (p["spoofed"] + p["compromised"])
    p["spoofed"] *= scale
    p["compromised"] *= scale
    p["genuine"] = 1 - rate
    return world


def main():
    cfg = load_assumptions()
    amount = 500_000

    print(f"All numbers are ASSUMED. Amount: INR {amount:,}\n")
    print(f"{'policy':<20}{'cost/request':>14}{'genuine rejected':>19}{'fraud approved':>17}")
    for name, policy in POLICIES.items():
        r = score(policy, cfg, cfg, amount)
        print(f"{name:<20}{r['cost']:>14,.0f}{r['genuine_rejected']:>19.2%}{r['fraud_approved']:>17.1%}")

    print("\nWhen the real fraud rate differs from the agent's assumption:")
    print(f"{'true fraud rate':<20}{'agent':>10}{'always hold':>14}")
    for rate in (0.001, 0.005, 0.03, 0.10):
        world = with_fraud_rate(cfg, rate)
        costs = [score(p, cfg, world, amount)["cost"] for p in (agent_policy, always_hold)]
        print(f"{rate:<20.1%}{costs[0]:>10,.0f}{costs[1]:>14,.0f}")

    print("\nWhen a wrong rejection really costs more than the agent assumed:")
    print(f"{'true cost':<20}{'agent':>10}{'always hold':>14}")
    for d_rej in (500, 2_500, 10_000, 25_000):
        world = copy.deepcopy(cfg)
        world["costs"]["wrong_reject"] = d_rej
        costs = [score(p, cfg, world, amount)["cost"] for p in (agent_policy, always_hold)]
        print(f"{d_rej:<20,}{costs[0]:>10,.0f}{costs[1]:>14,.0f}")


if __name__ == "__main__":
    main()
