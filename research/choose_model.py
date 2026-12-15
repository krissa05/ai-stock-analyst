"""Choose the model using 2017-2019 only. The 2020+ holdout is not touched here."""
import sys; sys.path.insert(0, ".")
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from research.dataset import build, walk_forward

d = build()
models = {
  "logistic": lambda: make_pipeline(StandardScaler(), LogisticRegression(C=0.01, max_iter=500)),
  "trees": lambda: HistGradientBoostingClassifier(max_iter=120, max_depth=3, learning_rate=0.03, min_samples_leaf=500, l2_regularization=10, random_state=0, early_stopping=False),
}
for n, f in models.items():
    r = walk_forward(d, f, 2017, 2019)
    print(n, "n", len(r), "AUC %.4f" % roc_auc_score(r.up, r.p), "logloss %.5f vs base %.5f" % (log_loss(r.up, r.p), log_loss(r.up, r.base)),
          "acc %.3f always-up %.3f" % (((r.p > .5) == r.up).mean(), r.up.mean()))
