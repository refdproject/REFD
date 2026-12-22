"""Build anonymous reference pages for in-browser batch export.

The reference table covers every possible combination of the seven answer choices.
It contains no survey records. Selecting and processing a participant CSV happens in JS.
"""
from base64 import b64encode
from itertools import product
import json

import joblib
import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from threadpoolctl import threadpool_limits

from advice import recommendations
from awareness_report import add_personal_report, new_document, participant_label
from model import BUDGET, CLUSTER_LEVEL, FEATURES, FREQUENCY, KMEANS_FEATURES, MODELS, ROOT, load_kmeans, native_scores


def b64(data):
    return b64encode(data).decode("ascii")


@st.cache_data(show_spinner=False, max_entries=1)
def _component(asset_versions):
    # No file selections, participants or responses enter this cached function.
    options = [BUDGET if name == "budgeting_habit" else FREQUENCY for name in FEATURES]
    rows = np.array(list(product(*(range(1, len(choices) + 1) for choices in options))))
    with threadpool_limits(limits=1):
        primary, review = native_scores(joblib.load(MODELS / "financial_model.joblib"), rows)
        spending = np.maximum(primary, review) > 0.5
        behavior = load_kmeans()
        inputs = pd.DataFrame(rows, columns=FEATURES)[KMEANS_FEATURES]
        clusters = behavior["model"].predict(behavior["scaler"].transform(inputs))
    levels = np.array([CLUSTER_LEVEL[int(cluster)][0] for cluster in clusters])
    templates = new_document()
    positions = np.empty(len(rows), dtype=np.uint8)
    for page, (s, level, budget, mood_present) in enumerate(product(range(2), range(3), range(3), range(2))):
        result = {"spending": s, "behavior": level}
        choices = {"budgeting_habit": BUDGET[budget], "mood_influence": "often" if mood_present else "never"}
        result["recommendations"] = recommendations(result, choices, offline=True)
        add_personal_report(templates, result, reserve_label=True)
        mask = ((spending == s) & (levels == level) & (rows[:, 2] == budget + 1)
                & ((rows[:, 4] != 1) == bool(mood_present)))
        positions[mask] = page
    labels = new_document()
    for number in range(1, 61):
        labels.add_page()
        participant_label(labels, number)
    assets = dict(features=FEATURES, choices=options, index=b64(positions.tobytes()),
                  templates=b64(templates.output()), labels=b64(labels.output()))
    web = ROOT / "web_reports"
    vendor = [web / "pdf-lib.min.js", web / "jszip.min.js"]
    scripts = "\n".join(f"<script>{file.read_text(encoding='utf-8')}</script>" for file in vendor)
    return ((web / "reports.html").read_text(encoding="utf-8").replace("<!--LIBRARIES-->", scripts)
            .replace("<!--REFERENCE_DATA-->", json.dumps(assets, separators=(",", ":")))
            .replace("/*REPORT_APPLICATION*/", (web / "reports.js").read_text(encoding="utf-8")))


def show_reports():
    st.subheader("Participant reports")
    files = [*list((ROOT / "web_reports").iterdir()), *list(MODELS.iterdir()),
             *(ROOT / n for n in ("awareness_report.py", "model.py", "advice.py", "seasonal_offers.py",
                                  "refd-mark.png", "fonts/NotoSansArabic.ttf"))]
    version = tuple(sorted((f.name, f.stat().st_mtime_ns) for f in files if f.is_file()))
    components.html(_component(version), height=245, scrolling=True)
