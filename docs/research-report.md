# Can daily price data predict a stock's next 10 days?

A test on 70 large Indian and US shares, 2010 to 2026.

> **Draft.** The code, the tests and this text were prepared with an AI assistant. Every figure comes from `api/model/track_record.json` or `api/model/comparison.json`, which the commands at the end rebuild.

## Summary

- **How far a price moves is predictable.** An 80% price range held 78.4% of the time on unseen data, and 77% in volatile periods, where a fixed range held 65%.
- **Which way it moves is not, as far as this test can show.** The live model called direction correctly 54.3% of the time. Always saying "up" scores 54.9%.
- **More complex models did not change that.** XGBoost and Random Forest ranked stock-days slightly better than chance from 2020, but worse than chance in 2017 to 2019, and earned no more when traded.
- **No timing strategy beat holding.** Holding the same shares returned 21.8% a year, the model 5.6% and the app's BUY/SELL verdict 1.3%.

## 1. Problem statement

Retail stock apps show BUY and SELL signals built from indicators such as RSI and MACD, usually without saying how often they were right. This project asks three questions:

1. Do those signals, or a model trained on similar inputs, predict whether a share will be higher in 10 trading days?
2. If direction cannot be predicted, can the likely size of the move be?
3. Would trading on the predictions beat simply holding?

## 2. Dataset and sources

| Item | Detail |
|---|---|
| Source | Yahoo Finance daily prices through `yfinance`, adjusted for splits and dividends |
| Shares | 70: 36 listed on the NSE in India and 34 in the US |
| Indexes | NIFTY 50 and S&P 500, used as model inputs and as benchmarks |
| Period | January 2010 to December 2026. The first 252 days of each share only feed the indicators |
| Test set | 120,688 predictions, 1 January 2020 to 1 December 2026 |

**Survivorship bias:** the shares were picked from today's large companies, so businesses that shrank or failed are missing. This flatters every strategy that owns shares, and holding most of all.

## 3. Feature engineering

Each prediction uses 18 inputs, all known at the close of that day.

| Group | Inputs |
|---|---|
| Recent returns | 5, 21, 63 and 126 days, and 12-month momentum without the latest month |
| Volatility | 21-day volatility, and its recent trend |
| Indicators | RSI, MACD histogram, Bollinger position, ADX, Stochastic |
| Position and volume | Distance from the high, volume trend |
| Market | Index return over 21 and 126 days, index volatility, 63-day return relative to the index |

The C++ engine calculates them. Automated tests check it against a separate pandas version, and check that changing future prices never alters past values.

**Target:** whether the close 10 trading days later is above today's close.

## 4. Model selection

Logistic regression and boosted trees were compared on 2017 to 2019 only. Neither beat the simple long-run rate of rises, so the simpler model was kept for direction: it is easier to explain, and its output can be traced to each input.

The range model has two steps. A linear regression predicts the size of the move from the share's volatility, its trend and the market's volatility. The range then uses the 10% and 90% points of past moves relative to that predicted size.

**Added later:** XGBoost and Random Forest were tested *after* the 2020+ results of the live model were known. Each had one setting, fixed before running, with no tuning. Their 2020+ scores are still a second look at the same data, not a fresh test.

## 5. Training methodology

- Models are refitted each January on all earlier data and then predict that year.
- A training row is dropped if its 10-day outcome was not yet known on 1 January.
- Inputs are standardised using the training data only.

| Model | Settings |
|---|---|
| Logistic regression | C = 0.01 |
| XGBoost | 150 trees, depth 3, learning rate 0.03, 70% row and column sampling |
| Random Forest | 300 trees, depth 6, at least 300 rows in each leaf |

## 6. Validation methodology

- **Ranking score (AUC):** 0.5 is a coin flip and 1.0 is perfect.
- **Log loss:** judges the probabilities, against always quoting the long-run rate of rises.
- **Uncertainty:** 95% ranges come from resampling whole months, because nearby days and shares move together.
- **Trading:** equal money in each share, which is either held or in cash. Trades happen at the next day's open and cost 0.2% each. Cash earns nothing.
- **Benchmarks:** holding the same shares, the indexes, the app's BUY/SELL verdict, and 500 runs of random trading with the model's time in the market and number of trades.

## 7. Results

### Price range

| Recent behaviour of the share | This model held | A fixed range held |
|---|---|---|
| Calm | 79% | 87% |
| Normal | 78% | 78% |
| Volatile | 77% | 65% |
| **All** (target 80%) | **78.4%** | |

The 95% range for the overall figure is 76.6% to 80.1%.

### Direction

| Model | AUC 2017–2019 | AUC 2020–2026 | 95% range | Correct | Log loss |
|---|---|---|---|---|---|
| Logistic regression (live) | 0.492 | 0.512 | 0.485 to 0.538 | 54.3% | 0.6888 |
| XGBoost | 0.490 | 0.529 | 0.509 to 0.551 | 54.9% | 0.6891 |
| Random Forest | 0.488 | 0.527 | 0.506 to 0.550 | 54.9% | 0.6875 |
| Always the long-run rate | | 0.5 | | 54.9% | 0.6886 |

The tree models' 2020+ ranges sit just above 0.5. I do not count this as a working signal, for four reasons:

1. Both scored below 0.5 in 2017 to 2019, so the effect did not hold across periods.
2. They were tested after the 2020+ results were known, and trying several models raises the chance that one looks good by luck.
3. Neither was correct meaningfully more often than always saying "up": XGBoost was ahead by 0.007 percentage points, and Random Forest scored exactly the same.
4. Traded with the same rules, they returned 5.5% (XGBoost) and 5.3% (Random Forest) a year, against 5.6% for the live model.

In the other direction, Random Forest's log loss was slightly better than the long-run rate (0.6875 against 0.6886). That makes it the one to re-test on fresh data.

The BUY/SELL verdict also showed no edge: prices rose 55.0% of the time after a BUY, 54.9% after a SELL and 54.9% on any day.

### Trading

| Strategy, 2020–2026 | Return a year | Sharpe ratio | Worst fall |
|---|---|---|---|
| Holding the 70 shares | 21.8% | 1.39 | −32% |
| Both indexes, in the same country mix | 12.8% | 0.87 | −35% |
| S&P 500 | 12.6% | 0.69 | −34% |
| NIFTY 50 | 11.5% | 0.72 | −38% |
| Following the model | 5.6% | 0.50 | −29% |
| Random trading, average | 5.0% | 0.83 | |
| Following the BUY/SELL verdict | 1.3% | 0.23 | −17% |

- **Against luck:** the model returned more than 79% of the random runs. A result that rules out luck would need to beat about 97.5%.
- **Return for risk:** the model's Sharpe ratio is below the random average. Random runs switch each share at different times, which smooths the total, while the model tends to enter and leave many shares together.
- **Holding against the indexes:** part of the 9-point gap comes from picking today's winners. Index figures also leave out dividends, while share prices include them.

### What the live model relies on

Each input was shuffled in turn to see how far the AUC fell on unseen data.

| Input | Fall in AUC | 95% range |
|---|---|---|
| Market return, 126 days | 0.0148 | 0.0000 to 0.0281 |
| Market volatility, 21 days | 0.0102 | 0.0019 to 0.0178 |
| Share's return, 63 days | 0.0041 | −0.0051 to 0.0121 |
| MACD histogram | 0.0035 | −0.0011 to 0.0089 |
| Distance from the high | 0.0015 | −0.0002 to 0.0033 |
| ADX | 0.0014 | 0.0001 to 0.0032 |

What little the model uses is mostly about the whole market, not the individual share. Popular indicators such as RSI and Stochastic added nothing measurable. Correlated inputs can hide each other in this test, so a small figure does not prove an input is useless.

## 8. Limitations

- **Survivorship bias** in the choice of shares, described above.
- **One test period.** 2020 to 2026 includes one crash and a long rise; other periods may differ.
- **Reused test data.** The tree models were added after the first results were seen.
- **Large companies only.** Small companies may behave differently, and cost more to trade.
- **Simple costs.** A flat 0.2% ignores taxes, price impact and differences between brokers.
- **Price and volume only.** Company results and news are not model inputs, because reliable versions as known on each past date were not available.
- **The range is slightly too narrow:** 78.4% against a target of 80%.

## 9. Future improvements

1. Keep recording live predictions. A daily job has saved them since December 2026, before their outcome is known (see the `live-record` branch). It is the only fully fresh test, and needs many months before it says much.
2. Use past index membership, including companies that were later removed, to reduce survivorship bias.
3. Predict returns relative to the market, which separates choosing shares from timing the market.
4. Add company results with their publication dates.
5. Correct the range using its recent hit rate, so it stays closer to 80%.

## Reproduce it

```bash
pip install -r requirements-dev.txt
python -m research.train      # live model and track record
python -m research.compare    # tree models, benchmarks and feature importance
```

Yahoo revises its data, so a fresh download can change the last digits.

Educational project. Not investment advice.
