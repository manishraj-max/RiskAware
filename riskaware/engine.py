"""Decision core: clues -> belief (Bayes) -> expected cost -> action.

No I/O apart from loading the assumptions, so it is easy to test and to put behind an API.
"""
import json
import math
from pathlib import Path

STATES = ("genuine", "spoofed", "compromised")


def load_assumptions(path=Path(__file__).with_name("assumptions.json")):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def prior(cfg, recent_change=False):
    """Starting belief. A supplier who changed bank recently gets a higher fraud prior."""
    p = dict(cfg["priors"])
    if recent_change:
        for state in ("spoofed", "compromised"):
            p[state] *= cfg["recent_change_multiplier"]
        p["genuine"] = 1 - p["spoofed"] - p["compromised"]
    if any(v < 0 for v in p.values()) or not math.isclose(sum(p.values()), 1):
        raise ValueError(f"prior is not a probability distribution: {p}")
    return p


def posterior(cfg, clues, recent_change=False):
    """Bayes' rule over the three states.

    clues maps a clue name to True (seen), False (checked, not seen) or None (not checked).
    Clues are treated as independent within each state (a known simplification).
    """
    belief = prior(cfg, recent_change)
    for name, seen in clues.items():
        if name not in cfg["likelihoods"]:
            raise ValueError(f"unknown clue: {name}")
        if seen is None:
            continue
        for state in STATES:
            p = cfg["likelihoods"][name][state]
            belief[state] *= p if seen else 1 - p
    total = sum(belief.values())
    if total == 0:
        raise ValueError("these clues are impossible under every state")
    return {state: value / total for state, value in belief.items()}


def action_costs(cfg, state, amount):
    """What each action costs if `state` is the truth."""
    c = cfg["costs"]
    if state == "genuine":
        return {"approve": 0, "hold": c["callback"] + c["delay"], "reject": c["wrong_reject"]}
    missed = 1 - cfg["callback_catch_rate"][state]
    hold = c["callback"] + missed * amount
    if state == "compromised":
        hold += c["compromise_delay"]  # attacker keeps mailbox access until the callback
    return {"approve": amount, "hold": hold, "reject": 0}


def expected_costs(cfg, belief, amount):
    per_state = {s: action_costs(cfg, s, amount) for s in STATES}
    return {a: sum(belief[s] * per_state[s][a] for s in STATES)
            for a in ("approve", "hold", "reject")}


def decide(cfg, clues, amount, recent_change=False):
    """Full decision record: belief, costs, cheapest action, and whether a human must confirm."""
    if not (math.isfinite(amount) and amount > 0):
        raise ValueError("amount must be a positive number")
    belief = posterior(cfg, clues, recent_change)
    costs = expected_costs(cfg, belief, amount)
    action = min(costs, key=costs.get)
    return {
        "belief": belief,
        "expected_costs": costs,
        "action": action,
        "needs_human": action == "reject" or amount > cfg["human_approval_above"],
    }
