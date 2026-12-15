"""Encoding, training and prediction helpers shared by train_final.py and score.py."""
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
CAT = ["country", "solution_type", "currency", "role_family", "seniority"]
def levels_from(tr, cols): return {c: list(tr[c].value_counts()[lambda v: v >= 30].index) for c in cols if c in CAT}
def encode(df, cols, levels):
    num = [c for c in cols if c not in CAT]; ca = [c for c in cols if c in CAT]; parts = [df[num].values.astype(float)]
    for c in ca:
        m = {l: i for i, l in enumerate(levels[c])}; parts.append(df[c].map(lambda v: np.nan if pd.isna(v) else m.get(v, len(m))).values.astype(float)[:, None])
    return np.hstack(parts), [False] * len(num) + [True] * len(ca)
def new_model(mask, seed): return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150, min_samples_leaf=40, l2_regularization=1.0, categorical_features=mask, random_state=seed)
def fit(tr, cols, y, seeds=(0, 1, 2)):
    lv = levels_from(tr, cols); X, mask = encode(tr, cols, lv); return dict(models=[new_model(mask, s).fit(X, y) for s in seeds], levels=lv, cols=cols)
def predict_raw(b, df):
    X, _ = encode(df, b["cols"], b["levels"]); return np.mean([m.predict_proba(X)[:, 1] for m in b["models"]], axis=0)
