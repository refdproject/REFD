"""Fit and save the approved two-part financial model on the real survey data."""
import os
from tempfile import NamedTemporaryFile
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from model import FEATURES, MODELS, ROOT, compact, encode, review_inputs

TARGET = {"never": 0, "rarely": 0, "sometimes": 0, "often": 1, "always": 1}


def train_pair(rows, targets):
    indicators = [compact(row) for row in rows]
    scaler = StandardScaler().fit(indicators)
    common = dict(booster="gbtree", objective="binary:logistic", eval_metric="logloss",
                  random_state=42, n_jobs=1, scale_pos_weight=1.0)
    primary = XGBClassifier(**common, n_estimators=100, max_depth=6, learning_rate=0.30, reg_lambda=1.0)
    primary.fit(scaler.transform(indicators), targets)
    review = XGBClassifier(**common, n_estimators=40, max_depth=1, learning_rate=0.15, reg_lambda=2.0,
                           enable_categorical=True, feature_types=["c", "c"], max_cat_to_onehot=1,
                           min_child_weight=0.5)
    review.fit(review_inputs(rows), targets)
    return scaler, primary, review


if __name__ == "__main__":
    survey = pd.read_csv(ROOT / "real_behavior_data.csv")
    rows = np.asarray([encode(r) for r in survey[list(FEATURES)].to_dict("records")])
    targets = survey["end_month_struggle"].map(TARGET).to_numpy(dtype=int)
    models = train_pair(rows, targets)
    final = MODELS / "financial_model.joblib"
    with NamedTemporaryFile(dir=MODELS, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        joblib.dump(models, pending, compress=3)
        os.replace(pending, final)
    finally:
        pending.unlink(missing_ok=True)
    print(f"Saved the financial model fitted on {len(rows)} survey responses.")
