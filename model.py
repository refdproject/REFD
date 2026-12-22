"""Convert the survey answers into a financial prediction and a behavior group."""
import hashlib
import warnings
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.exceptions import InconsistentVersionWarning
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
FEATURES = ("saving_frequency", "unplanned_purchase_frequency", "budgeting_habit",
            "Discount_influence", "mood_influence", "mood_shopping_frequency",
            "purchase_regret_frequency")
FREQUENCY = ("never", "rarely", "sometimes", "often", "always")
BUDGET = ("no_budget", "budget_inconsistent", "budget_followed")
CLUSTER_LEVEL = {0: (0, "منخفض"), 2: (1, "متوسط"), 1: (2, "مرتفع")}
KMEANS_FEATURES = ["mood_influence", "Discount_influence", "unplanned_purchase_frequency", "saving_frequency"]
KMEANS_SHA256 = "3b71d0c14357eb0640796dbe73128304294459aaeda1053dd1ec8fbb4ef68a8c"


def encode(answers):
    if set(answers) != set(FEATURES):
        raise ValueError("The seven survey answers are required.")
    row = []
    for name in FEATURES:
        value = answers[name]
        options = BUDGET if name == "budgeting_habit" else FREQUENCY
        if name == "saving_frequency" and value == "never_save":
            value = "never"
        row.append(options.index(value) + 1)
    return row


def compact(row):
    saving, unplanned, budget, discount, mood, shopping, regret = row
    management = ((saving - 1) / 4 + (budget - 1) / 2) / 2
    impulse = (unplanned + discount - 2) / 8
    mood_effect = (mood + shopping - 2) / 8
    regret = (regret - 1) / 4
    return [management, impulse, mood_effect, regret, regret**2,
            (1 - management) * impulse, (1 - management) * mood_effect]


def review_inputs(rows):
    """Saving and regret categories: never, rarely, sometimes, often/always."""
    return (np.minimum(rows[:, [0, 6]], 4) - 1).astype(np.float32)


def native_scores(fitted, rows):
    scaler, primary, review = fitted
    indicators = scaler.transform([compact(row) for row in rows])
    return primary.predict_proba(indicators)[:, 1], review.predict_proba(review_inputs(rows))[:, 1]


def load_kmeans():
    path = MODELS / "behavior_kmeans.pkl"
    if hashlib.sha256(path.read_bytes()).hexdigest() != KMEANS_SHA256:
        raise ValueError("The saved K-Means model differs from the verified team model.")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", InconsistentVersionWarning)
        return joblib.load(path)


class FinancialAIEngine:
    """Run the two financial classifiers and the behavior clustering model."""

    def __init__(self):
        self.financial = joblib.load(MODELS / "financial_model.joblib")
        self.behavior = load_kmeans()

    def behavior_group(self, row):
        inputs = pd.DataFrame(row, columns=FEATURES)[KMEANS_FEATURES]
        with threadpool_limits(limits=1):
            scaled = self.behavior["scaler"].transform(inputs)
            cluster = int(self.behavior["model"].predict(scaled)[0])
        level, mood = CLUSTER_LEVEL[cluster]
        return cluster, level, mood

    def predict(self, answers):
        row = np.asarray([encode(answers)])
        first, second = native_scores(self.financial, row)
        spending = int(first[0] > 0.5 or second[0] > 0.5)
        cluster, level, mood = self.behavior_group(row)
        return dict(spending=spending, behavior=level, mood_level=mood, group=f"{spending}{level}",
                    kmeans_cluster=cluster, xgboost_behavior_score=float(first[0]),
                    xgboost_review_score=float(second[0]))


def predict(answers):
    """Single-user entry point for the app and evaluation dashboard."""
    return FinancialAIEngine().predict(answers)
