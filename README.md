# AI Stock Analyst

A stock research app for Indian and US shares with a C++ engine, a tested prediction model and a public record of every test prediction, right or wrong.

![Dashboard](docs/dashboard.png)

## What it does

- **Dashboard:** candlestick chart with the likely range drawn ahead, verdict, nine signals, markets and watchlist. Teal means buy or strong, rose means sell or weak. Light and dark themes.
- **Analyse any stock:** RSI, MACD, Bollinger Bands, Stochastic, ATR, ADX, VWAP, OBV, charts, a BUY/SELL verdict and a trade setup.
- **Likely price range:** where the price should be in 10 trading days, 80% of the time.
- **Track record:** results on 120,688 predictions the model had never seen, with past predictions you can check stock by stock.
- **Live record:** new predictions are saved to GitHub after every trading day, before anyone knows the outcome, and scored 10 trading days later.
- **Practice trading:** buy with pretend money, sized by risk, with a stop loss and target.
- **AI chat:** answers from the app's own numbers and recent headlines. Built-in replies take over if no AI key is set.

![Track record page](docs/track-record.png)

## What the testing found

Tested on 70 large shares, January 2020 to December 2026, with the model refitted each January on past data only.

| Question | Result |
|---|---|
| Does the 80% price range hold? | **Yes: 78% of the time.** In volatile periods it held 77%; a fixed range held 65%. |
| Can the model call up or down? | **No.** 54% correct, while always saying "up" scores 55%. AUC 0.512, 95% range 0.485 to 0.538. |
| Does the BUY/SELL verdict work? | **No.** Prices rose 55% of the time after a BUY, after a SELL and on any day. |
| Does trading on either beat holding? | **No.** After costs: holding 21.8% a year, the model 5.6%, the verdict 1.3%. |
| Do more complex models help? | **Not dependably.** XGBoost (AUC 0.529) and Random Forest (0.527) ranked days slightly better than chance from 2020, but worse than chance in 2017 to 2019, and earned no more. |
| Is the model better than luck? | **Not clearly.** It beat 79% of 500 random traders with the same habits. NIFTY 50 returned 11.5% a year and the S&P 500 12.6%, before dividends. |

Methods, full results and limits are in the [research report](docs/research-report.md).

So the app shows "No clear edge" for direction, and leads with the range, which is useful for setting stops and position sizes.

### How the test avoids fooling itself

- The model type was chosen on 2017 to 2019 only. The 2020+ data was then scored with the rules already fixed.
- Training rows are dropped if their 10-day outcome was not known before the test year began.
- The tree models were added after the 2020+ results were known, so they are a second look and not a fresh test.
- Trades happen at the next day's open and cost 0.2% each.
- Uncertainty comes from resampling whole months, because nearby days are not independent.
- **Known bias:** the shares were picked from today's large companies, so failed ones are missing. This flatters holding most.

### Live record

Any backtest can be doubted, because its author saw the results. So a [scheduled job](.github/workflows/live-record.yml) saves the model's predictions for 70 shares after each trading day to the [`live-record` branch](https://github.com/krissa05/ai-stock-analyst/tree/live-record), where each commit has a public timestamp. Saved predictions are never edited, missed days are never filled in, and the rules were fixed before the first one ([`research/live.py`](research/live.py)).

## C++ engine

`engine/quant.hpp` is a C++17 library with rolling statistics in constant time per day, and no Python in it. Pybind11 connects it to the app. Tests check that it matches a separate pandas version and that changing future prices never alters past results.

295,000 days of prices, one thread, against the pandas/numpy version:

| Task | C++ | Python | Faster by |
|---|---|---|---|
| Indicators and model inputs | 190 ms | 2,569 ms | 14× |
| Verdict for every day | 70 ms | 1,999 ms | 29× |
| Backtest | 5 ms | 863 ms | 161× |

## How it fits together

```mermaid
flowchart LR
  B[Browser<br/>practice portfolio saved here] --> A[FastAPI server]
  A --> E[C++ engine<br/>Python fallback]
  A --> Y[Yahoo Finance<br/>prices and headlines]
  A --> L[AI provider<br/>key stays on the server]
  R[Offline training] --> J[Model and track record files] --> A
```

## Run it

You need Python 3.12. With a C++ compiler the C++ engine is built during the install; without one, the app uses its Python version.

```bash
pip install -r requirements.txt
uvicorn api.index:app --port 8000
```

Open http://localhost:8000. For AI chat, copy `.env.example` to `.env`, fill it in, and add `--env-file .env` to the second command.

```bash
pip install -r requirements-dev.txt
python -m pytest                      # engine and server tests
node --test tests/portfolio.test.js   # practice trading tests
python -m research.train              # retrain and rebuild the track record
python -m research.compare            # tree models, benchmarks, feature importance
python -m research.benchmark          # rerun the speed test
```

## API

| Route | Returns |
|---|---|
| `POST /api/analyze` | Indicators, verdict, trade setup and chart data |
| `POST /api/chat` | Chat reply |
| `GET /api/chart/{ticker}` | One year of candles and indicators |
| `GET /api/overview?tickers=` | Latest prices for up to 12 symbols |
| `GET /api/predict/{ticker}` | 10-day range, chance of a rise and what moved it |
| `GET /api/backtest/{ticker}` | Five years of following the verdict against holding |
| `GET /api/track-record` | Test results |
| `GET /api/live-record` | Totals of the daily live record |
| `GET /api/track-record/{ticker}` | Past predictions for one stock |

Educational project. Not investment advice, and not SEBI-registered.
