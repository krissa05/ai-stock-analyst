# Quant upgrade: design (approved 2026-12-16)

**Why:** make this a top CV project for quant/finance applications: a fast C++ engine, a real
model, and an honest public track record. Visitors can act on a signal with practice money.

## Goals
- C++ engine computes indicators, runs backtests and builds the model's inputs. Speed-up over Python is measured.
- Model gives P(price is higher in 10 trading days). Tested only on unseen data, after costs. Says "no clear edge" when true.
- Track record shows every holdout prediction, right or wrong, next to simply holding.
- AI chat is grounded in the app's numbers and headlines. Keys stay on the server. Template replies remain the backup.
- Buy opens a ticket (size, stop, risk) and fills with practice money; portfolio is tracked.
- Clean design, mobile layout, tests, CI, README.

## Non-goals / anti-goals
- No real orders, broker logins or user accounts.
- Never claim accuracy the holdout does not support.
- Remove nothing: verdict, charts, search, chat, trade setup, quick picks all stay.

## Approaches
| | Trade-off |
|---|---|
| **pybind11 module inside the FastAPI app (picked)** | One deploy, typed arrays, testable against pandas. Needs a compiler at build time, so a Python fallback covers hosts without one. |
| Separate C++ HTTP service | Second server to host and wake up; slower overall on a free tier. |
| C++ command-line tool run by Python | Simple, but process start-up cost hides the speed gain. |

## Calls made by the builder
- Holdout protocol fixed before looking: choose model on 2017-2019, report once on 2020 onward, yearly refits, 10-day purge.
- Model is trained offline, exported to JSON; the server needs no scikit-learn.
- Markets covered by the model: NSE/BSE and US. Others say "not covered".
- Portfolio lives in the visitor's browser (free-tier server disk is wiped). Separate INR and USD wallets, so no FX.
- LLM is any OpenAI-compatible provider, set by three environment variables, with per-visitor and daily limits.
- The old verdict is shown beside the model with its own measured score.
- Added after testing showed no direction edge: an 80% price range model, which does hold up on unseen data.
