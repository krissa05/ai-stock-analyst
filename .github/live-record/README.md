# Live prediction record

Written by a scheduled job on GitHub, not by hand. Each commit shows when the predictions were saved.

- `predictions.csv`: the model's predictions, saved after each trading day. Never edited.
- `results.csv`: what happened 10 trading days later.
- `summary.json`: totals shown in the app.
- `companies.json`: company details for the app, refreshed weekly.

The rules are in `research/live.py` on the `main` branch.
