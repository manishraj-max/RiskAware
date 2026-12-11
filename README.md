# RiskAware

Triage for supplier requests to change bank details: **approve**, **hold** (call the supplier
back) or **reject**. The sender is hidden: genuine, spoofed, or inside a compromised mailbox.

```
clues -> Bayes' rule -> belief over 3 states -> expected cost of each action -> cheapest action
```

## Run

With Docker:

```
docker compose up -d --build --wait
```

Open http://127.0.0.1:8000 and sign in with `local-dev-key`. Set your own `RISKAWARE_API_KEY`
before running it anywhere other than your computer.

For development and tests (Python 3.10 or newer, Windows PowerShell):

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
docker compose up -d --wait db
.venv\Scripts\python -m unittest
```

The policy comparison needs no packages or database: `python -m riskaware.evaluate`.

## API

| Request | Does |
|---|---|
| `POST /emails` | read an email, then decide and store (needs Claude API access) |
| `POST /decisions` | decide from clues you supply (a repeated `message_id` is stored once) |
| `GET /decisions?status=pending` | approval queue |
| `GET /decisions/{id}` | one decision with belief and costs |
| `POST /decisions/{id}/review` | a person confirms or overrides |
| `GET /health` | service and database check |

All endpoints except `/health` need the `X-API-Key` header. It is one shared key: there are no
user accounts or rate limits, so it is not ready for public use. Interactive docs are at `/docs`.

## Reading emails

Set `ANTHROPIC_API_KEY` (from the Claude Console) before starting the server. Use synthetic
emails only: the text is sent to the Claude API.

- The model only reads: whether a bank change is asked, the new IFSC code, and urgency.
- It never sets a probability or picks the action.
- A reported IFSC code or urgency quote that is not in the email is discarded.
- If the model cannot be used, the request waits for a person.
- The IFSC codes and branch regions in `riskaware/branches.json` are made up.

`python -m riskaware.compare` tests three approaches on synthetic emails: always hold, the model
deciding by itself, and this hybrid. It makes about 128 paid API calls. **It has not been run
yet, so there are no results to report.**

## Results so far

**Simulated, with assumed numbers** (`riskaware/assumptions.json`). These show how the design
behaves, not how it would perform on real email. Payment of INR 5,00,000:

| Policy | Expected cost per request | Genuine suppliers rejected | Fraud approved |
|---|---|---|---|
| Agent | 936 | 5.42% | 0.0% |
| Always hold | 1,585 | 0.00% | 0.0% |
| Most likely state (ignores costs) | 6,513 | 0.49% | 43.3% |
| Always approve | 15,000 | 0.00% | 100.0% |

"Fraud approved" counts approvals only; the cost column includes fraud that a callback misses.

The agent does not always win:

- If real fraud is 0.1% of requests instead of the assumed 3%, always-hold is cheaper.
- If a wrong rejection really costs INR 25,000 instead of 2,500, always-hold is cheaper.
- It rejects about 1 in 18 genuine suppliers.

## Limitations

- Every probability and cost is an assumption.
- Clues are treated as independent within each state.
- The agent is scored with the same kind of model it decides with.
- The extra cost of a delayed alert on a compromised mailbox is set to 0.

## Status

- [x] Decision core and tests
- [x] Comparison with simple policies
- [x] REST API, PostgreSQL decision log, approval queue
- [x] LLM email reading with guardrails
- [ ] Three-way comparison run and results reported
- [x] Dashboard, API key, Docker
- [ ] CI run on GitHub (workflow written, not yet run)
- [ ] Public deployment
