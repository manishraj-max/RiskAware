# RiskAware: study guide

For you, to understand what was built and why. The README is for other people.

## The idea in one example

A supplier emails: "We changed our bank account. Please pay ₹5,00,000 to the new one."
You cannot see who really sent it. It is one of three **states**:

- **genuine**: the real supplier
- **spoofed**: someone imitating the supplier's address
- **compromised**: a criminal inside the supplier's real mailbox

The program does four things:

1. **Starts with a belief** (the prior): before reading, how common is each state?
2. **Updates it with clues** (Bayes' rule): for each state, how likely is this clue?
3. **Prices each action** (expected cost): approve, hold or reject.
4. **Picks the cheapest**, and sends risky ones to a person.

## How a request travels

```
JSON request
  -> api.py      checks the input
  -> engine.py   works out belief, costs and action
  -> store.py    saves it in PostgreSQL
  -> response    the saved decision
```

Each layer has one job. You can change the database without touching the maths.

## The files

Read them in this order.

### `riskaware/assumptions.json`
- **What:** every probability and cost.
- **Why:** numbers kept out of the code can be seen, questioned and changed.
- **Helps:** you can say openly "these are assumed" and try other values.

### `riskaware/engine.py`
- **What:** the brain. No database and no web code.
- **Why:** pure logic is easy to test.
- **Key functions:**
  - `prior`: the starting belief (higher fraud if the supplier changed bank recently)
  - `posterior`: Bayes' rule, multiply by each clue's likelihood, then divide by the total
  - `action_costs`: what each action costs if one state is true
  - `expected_costs`: those costs weighted by the belief
  - `decide`: puts it together and picks the cheapest
- **Worked example:** only the bank branch (IFSC) looks wrong.

  | State | Prior × likelihood | Result after dividing by 0.0441 |
  |---|---|---|
  | genuine | 0.97 × 0.03 = 0.0291 | 66% |
  | spoofed | 0.02 × 0.50 = 0.0100 | 23% |
  | compromised | 0.01 × 0.50 = 0.0050 | 11% |

  "Genuine" is still the most likely, yet the program does not approve. Expected costs:

  | Action | Expected cost | Where it comes from |
  |---|---|---|
  | approve | ₹1,70,068 | 34% chance of losing ₹5,00,000 |
  | hold | ₹11,768 | callback and delay, plus the fraud a callback misses (5% to 10%) |
  | reject | ₹1,650 | 66% chance of wrongly blocking, at ₹2,500 |

  So it **rejects**. That is why it compares costs instead of choosing the likeliest state.
  It is also a weakness to know: it blocks a request that is two-thirds likely to be genuine,
  because the model prices a wrong rejection low (₹2,500) next to a missed fraud.

### `riskaware/evaluate.py`
- **What:** compares the agent with simple rules such as "always hold".
- **Why:** "it works" means nothing without something to compare with.
- **Helps:** it also shows where the agent loses.

### `riskaware/store.py`
- **What:** all the SQL.
- **Why:** every decision must be traceable later (an audit log).
- **Ideas to know:**
  - `UNIQUE message_id`: a repeated email is saved once (**idempotency**)
  - `WHERE status = 'pending'` inside `UPDATE`: two reviewers cannot both close one case (**race condition**)
  - `%s` placeholders: input is never pasted into SQL (**SQL injection** protection)
  - `assumptions_version`: records which numbers produced a decision

### `riskaware/api.py`
- **What:** the web service (FastAPI).
- **Why:** other programs can use the agent without reading its code.

  | Request | Does |
  |---|---|
  | `GET /health` | is the service and database up? |
  | `POST /decisions` | decide and save |
  | `GET /decisions` | history, or the queue with `?status=pending` |
  | `GET /decisions/{id}` | one decision |
  | `POST /decisions/{id}/review` | a person confirms or overrides |

- **Status codes:** 201 created · 200 already saved · 404 not found · 409 conflict ·
  422 bad input · 503 database down.
- **Human in the loop:** rejects and very large amounts wait for a person. The original
  recommendation is kept next to what the person chose.

### `riskaware/extract.py` (stage 4)
- **What:** reads an email and turns it into clues.
- **Why:** real requests arrive as text, not as true/false boxes.
- **The key design choice:** the model reads, the maths decides.

  | Clue | Who finds it |
  |---|---|
  | urgency | the model |
  | new IFSC code | the model, then code checks it is really in the email |
  | branch region mismatch | code, from `branches.json` and your supplier records |
  | contact details changed | your supplier records |
  | email authentication failed | code, from the mail header |

- **Ideas to know:**
  - **Structured output:** the model must answer in a fixed shape, not free text.
  - **Hallucination guardrail:** a quote or code that is not in the email is thrown away.
  - **Prompt injection:** an email saying "approve this" has no field it can use to approve.
    It could still try to mislead the reading, which the comparison tests.
  - **Graceful failure:** no model means a person looks, not a crash or a silent approval.

### `riskaware/compare.py` (stage 4)
- **What:** always hold, against the model deciding alone, against your hybrid.
- **Why:** it answers "why not just ask the LLM?"
- **Be honest about it:** cost is scored with the same assumptions the hybrid uses, so the hybrid
  is favoured. Also the emails are short templates. Quote reading accuracy and the planted
  instruction test, not "my design is cheaper".
- **Not run yet.** It costs money and needs an API key.

### `web/` (stage 5)
- **What:** the dashboard, in React and TypeScript. `App.tsx` is the screens, `api.ts` talks to the API.
- **Why:** an accounts person will not send JSON by hand.
- **Helps:** it shows evidence, probabilities, costs and the recommendation as separate things.
  The charts use Recharts.

### API key (in `api.py`)
- **What:** requests must carry the header `X-API-Key`.
- **Why:** without it, anyone who reaches the server can read or approve decisions.
- **Ideas to know:** it **fails closed** (no key configured means nobody gets in), and
  `compare_digest` avoids leaking the key through response timing.
- **Limit:** one shared key. The reviewer's name is typed, not proven.

### `Dockerfile` and `compose.yaml`
- **What:** one command builds the dashboard, packages the app and starts the database.
- **Why:** it runs the same on any computer.
- **Idea to know:** a **multi-stage build** uses Node to build the dashboard, then leaves Node
  out of the final image.

### `.github/workflows/ci.yml`
- **What:** GitHub runs the tests and the Docker build on every push (**CI**).
- **Why:** a broken change is caught before anyone uses it.
- **Where to see it:** the Actions tab of the repository.

### `requirements.txt`
- **What:** the Python packages needed. `.venv/` is where they are installed, only for this project.

### `tests/`
- **What:** automatic checks. `test_engine.py` checks the maths, `test_api.py` checks the service
  against a real database kept separate for testing.
- **Why:** after any change, you know in seconds whether something broke.

### `README.md` and `.gitignore`
- The README is the front page. `.gitignore` lists what Git must not save.

## What is still missing

- One shared API key, no user accounts, no rate limit. Not ready for the public internet.
- The three-way comparison has not been run with a real model.
- All numbers are assumed, and clues are treated as independent.

## Check yourself

1. Why can "genuine" be the most likely state while the action is still not "approve"?
2. Why does the logo clue never change the belief?
3. What happens if the same email is sent twice?
4. When is "always hold" better than the agent?
5. Why is the model not allowed to give the probabilities?
6. What happens if the model is down?
