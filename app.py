"""Streamlit presentation of the REFD models and their survey evaluation."""
import numpy as np
import pandas as pd
import streamlit as st
from sklearn.metrics import balanced_accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

from model import BUDGET, FEATURES, FREQUENCY, ROOT, encode, predict, native_scores
from model import CLUSTER_LEVEL, KMEANS_FEATURES, load_kmeans
from threadpoolctl import threadpool_limits
from advice import recommendations
from seasonal_offers import CATALOG, COLUMNS, offer_caption, offer_note, offer_rows, riyadh_today, select_offers
from awareness_report import REPORT_LAYOUT, prediction_pdf
from browser_reports import show_reports
from train import TARGET, train_pair

if st.query_params.get("view") in ("app", "admin"):
    from cloud import show
    show()
    st.stop()


LABELS = ["Saving frequency", "Unplanned purchase frequency", "Budgeting habit",
          "Discount influence", "Mood influence", "Mood shopping frequency", "Purchase regret frequency"]
INDICATORS = ["Money management", "Impulsive buying", "Mood-related shopping", "Purchase regret",
              "Squared regret", "Impulse × weak management", "Mood × weak management"]
UPDATED = "XGBoost (indicators + saving and regret review)"
RAW = "XGBoost (raw survey answers)"
TREE = "Decision tree (depth 2)"
PRIMARY = "XGBoost (behavioral indicators)"
BASELINE = "Baseline (majority class)"


@st.cache_data(show_spinner=False)
def evaluate_split(x, y, seed, model_names):
    """Fit each method on identical training rows. Each row is tested once."""
    predictions = {name: np.empty(len(y), dtype=int)
                   for name in model_names}
    importance, review_importance = [], []
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=seed).split(x, y):
        raw = XGBClassifier(random_state=42, eval_metric="logloss", enable_categorical=False, n_jobs=1)
        tree = DecisionTreeClassifier(max_depth=2, random_state=42)
        predictions[BASELINE][te] = np.bincount(y[tr]).argmax()
        predictions[RAW][te] = raw.fit(x[tr], y[tr]).predict(x[te])
        predictions[TREE][te] = tree.fit(x[tr], y[tr]).predict(x[te])
        fitted = train_pair(x[tr], y[tr])
        first, second = native_scores(fitted, x[te])
        predictions[PRIMARY][te] = first > 0.5
        predictions[UPDATED][te] = (first > 0.5) | (second > 0.5)
        importance.append(fitted[1].feature_importances_)
        review_importance.append(fitted[2].feature_importances_)

    rows = []
    for name, predicted in predictions.items():
        tn, fp, fn, tp = confusion_matrix(y, predicted, labels=[0, 1]).ravel()
        rows.append({"Model": name, "Accuracy (%)": 100 * (tn + tp) / len(y),
                     "Correct": tn + tp, "Difficulty detected": tp, "False alarms": fp,
                     "Balanced accuracy (%)": 100 * balanced_accuracy_score(y, predicted),
                     "Macro F1 (%)": 100 * f1_score(y, predicted, average="macro", zero_division=0)})
    return (pd.DataFrame(rows).set_index("Model"), predictions,
            np.mean(importance, axis=0), np.mean(review_importance, axis=0))


def show_comparison(summary, respondents, difficulty_cases):
    """Compare scores and respondent counts for all models in one view."""
    titles = {
        UPDATED: "XGBoost (final model)",
        PRIMARY: "XGBoost with behavioral indicators",
        RAW: "XGBoost on raw survey answers",
        TREE: "Decision tree (depth 2)",
        BASELINE: "Baseline (majority class)",
    }
    # Percentages share a 0–100 scale. Counts use the population eligible for each outcome.
    metrics = [
        ("Accuracy (%)", "Accuracy", None),
        ("Balanced accuracy (%)", "Balanced accuracy", None),
        ("Macro F1 (%)", "Macro F1", None),
        ("Correct", "Correct predictions", respondents),
        ("Difficulty detected", "Difficulty detected", difficulty_cases),
        ("False alarms", "False alarms", respondents - difficulty_cases),
    ]
    headings = "".join(f'<th scope="col">{label}</th>' for _, label, _ in metrics)
    rows = []
    for name, title in titles.items():
        cells = []
        for column, label, total in metrics:
            value = summary.at[name, column]
            if total is None:
                display = f"{value:.2f}%"
                percent = value
            else:
                count = f"{value:.2f}".rstrip("0").rstrip(".")
                display = f"{count} / {total}"
                percent = 100 * value / total if total else 0
            cells.append(f'<td><small class="refd-mobile-label" aria-hidden="true">{label}</small>'
                         f'<span>{display}</span><i aria-hidden="true"><b style="width:{percent:.4f}%"></b></i></td>')
        row_class = "refd-final" if name == UPDATED else ""
        rows.append(f'<tr class="{row_class}"><th scope="row">{title}</th>{"".join(cells)}</tr>')

    st.html("""
      <style>
      .refd-comparison {container-type:inline-size}
      .refd-results {width:100%; border-collapse:separate; border-spacing:0; table-layout:fixed;
        color:inherit; font-family:inherit; font-variant-numeric:tabular-nums}
      .refd-results th,.refd-results td {padding:.75rem .6rem; text-align:left;
        border:0; border-bottom:1px solid color-mix(in srgb,currentColor 16%,transparent)}
      .refd-results thead th {vertical-align:bottom; font-size:.86rem; line-height:1.25}
      .refd-results th:first-child {width:26%}
      .refd-results tbody th {font-size:.97rem}
      .refd-results td {font-size:.95rem; font-weight:600; vertical-align:middle}
      .refd-results td span {white-space:nowrap}
      .refd-results i {display:block; height:.3rem; margin-top:.35rem; border-radius:1rem;
        background:color-mix(in srgb,currentColor 12%,transparent)}
      .refd-results b {display:block; height:100%; border-radius:inherit; background:#73899a}
      .refd-results .refd-final {background:rgba(34,158,135,.09)}
      .refd-results .refd-final b {background:#14836f}
      .refd-results .refd-final th {box-shadow:inset 3px 0 #14836f}
      .refd-results .refd-mobile-label {display:none}
      @container (max-width:850px) {
        .refd-results, .refd-results tbody {display:block}
        .refd-results thead {position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
        .refd-results tbody tr {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));
          padding:.45rem .1rem .65rem; border-bottom:1px solid color-mix(in srgb,currentColor 16%,transparent)}
        .refd-results tbody th,.refd-results td {border:none; padding:.4rem .6rem}
        .refd-results tbody th:first-child {grid-column:1/-1;width:auto}
        .refd-results .refd-mobile-label {display:block;font-size:.78rem;font-weight:500;line-height:1.2;margin-bottom:.18rem}
      }
      @container (max-width:420px) {
        .refd-results tbody tr {grid-template-columns:repeat(2,minmax(0,1fr))}
      }
      </style>
      <div class="refd-comparison"><table class="refd-results" aria-label="Model evaluation metrics">
        <thead><tr><th scope="col">Model</th>""" + headings + "</tr></thead><tbody>"
      + "".join(rows) + "</tbody></table></div>")


@st.cache_data(show_spinner=False)
def behavior_levels(rows):
    behavior = load_kmeans()
    inputs = pd.DataFrame(rows, columns=FEATURES)[KMEANS_FEATURES]
    with threadpool_limits(limits=1):
        clusters = behavior["model"].predict(behavior["scaler"].transform(inputs))
    return [CLUSTER_LEVEL[cluster][0] for cluster in clusters]


def show_distribution(y):
    counts = np.bincount(y, minlength=2)
    total = len(y)
    st.html(f"""
      <style>
      .refd-dist {{display:flex;align-items:center;gap:clamp(1rem,4vw,3rem);flex-wrap:wrap;padding:.5rem 0}}
      .refd-pie {{width:9rem;aspect-ratio:1;border-radius:50%;flex:none;
        background:conic-gradient(#40678e 0 {100 * counts[0] / total:.6f}%,#b97320 0 100%)}}
      .refd-dist ul {{list-style:none;padding:0;margin:0}}
      .refd-dist li {{margin:.65rem 0}}
      .refd-dot {{display:inline-block;width:.7rem;height:.7rem;border-radius:50%;margin-right:.4rem}}
      </style>
      <div class="refd-dist" aria-label="Reported end-of-month difficulty">
        <div class="refd-pie" aria-hidden="true"></div>
        <ul><li><span class="refd-dot" style="background:#40678e"></span>Less frequent difficulty
        <strong>{counts[0]} of {total} ({counts[0] / total:.1%})</strong></li>
        <li><span class="refd-dot" style="background:#b97320"></span>Frequent difficulty
        <strong>{counts[1]} of {total} ({counts[1] / total:.1%})</strong></li></ul>
      </div>""")


def show_confusion(y, predictions):
    matrices = [confusion_matrix(y, predicted, labels=[0, 1]) for predicted in predictions]
    matrix = np.mean(matrices, axis=0)
    labels = (("Correctly ruled out", "False alarm"), ("Missed difficulty", "Detected difficulty"))
    rows = []
    for actual, row in enumerate(matrix):
        heading = ("Less frequent", "Frequent")[actual]
        cells = []
        for predicted, value in enumerate(row):
            shade = .08 + .30 * value / max(1, matrix.max())
            color = "28,151,123" if actual == predicted else "213,137,63"
            cells.append(f'<td style="background:rgba({color},{shade:.3f})">'
                         f'<strong>{value:g}</strong><small>{labels[actual][predicted]}</small></td>')
        rows.append(f'<tr><th scope="row">{heading}</th>{"".join(cells)}</tr>')
    st.html("""
      <style>
      .refd-matrix {border-collapse:separate;border-spacing:4px;table-layout:fixed;width:100%;max-width:50rem;color:inherit}
      .refd-matrix th,.refd-matrix td {border:0;padding:.5rem .65rem;text-align:center;overflow-wrap:break-word}
      .refd-matrix th {font-size:.87rem}.refd-matrix th:first-child {width:25%;text-align:left}
      .refd-matrix td {border-radius:.4rem}.refd-matrix strong {display:block;font-size:1.5rem}
      .refd-matrix small {display:block;font-size:.82rem}
      </style>
      <table class="refd-matrix" aria-label="Confusion matrix">
        <thead><tr><th scope="col">Reported difficulty</th><th scope="col">Predicted less frequent</th>
        <th scope="col">Predicted frequent</th></tr></thead><tbody>""" + "".join(rows) + "</tbody></table>")


def show_model_results(model_name, y, evaluations):
    predictions = [result[1][model_name] for result in evaluations]
    matrix_column, report_column = st.columns(2)
    with matrix_column:
        st.markdown("**Confusion matrix**")
        show_confusion(y, predictions)
    with report_column:
        st.markdown("**Classification report**")
        reports = []
        for predicted in predictions:
            report = classification_report(y, predicted, labels=[0, 1], zero_division=0, output_dict=True)
            reports.append(pd.DataFrame({k: report[k] for k in ["0", "1", "macro avg", "weighted avg"]}).T)
        per_class = pd.concat(reports).groupby(level=0, sort=False).mean().rename(
            index={"0": "Less frequent difficulty", "1": "Frequent difficulty"},
            columns={"precision": "Precision", "recall": "Recall", "f1-score": "F1", "support": "Respondents"})
        st.dataframe(per_class.round(3), width="stretch", key=f"report_{model_name}")


def show_feature_gain(labels, gains):
    ranked = pd.DataFrame({"Input": labels, "Average gain": gains}).sort_values("Average gain", ascending=False)
    st.dataframe(ranked, hide_index=True, width="stretch", column_config={
        "Input": st.column_config.TextColumn(width="large"),
        "Average gain": st.column_config.ProgressColumn(min_value=0., max_value=1., format="%.3f"),
    })


st.set_page_config(page_title="REFD – Model Evaluation", layout="wide")
st.title("REFD – Financial Behavior Analysis")
st.link_button("فتح تطبيق رفد", st.context.url + "?view=app&embed=true")
survey = pd.read_csv(ROOT / "real_behavior_data.csv")
x = np.array([encode(row) for row in survey[list(FEATURES)].to_dict("records")])
y = survey["end_month_struggle"].map(TARGET).to_numpy(dtype=int)
st.header("Dataset Overview")
counts = st.columns(3)
counts[0].metric("Real survey responses", len(survey))
counts[1].metric("Less frequent difficulty", int((y == 0).sum()))
counts[2].metric("Frequent difficulty", int(y.sum()))
data_tab, performance_tab, feature_tab, user_tab, reports_tab = st.tabs(
    ["Dataset Analysis", "Model Performance", "Feature Importance", "New User Prediction", "Participant Reports"]
)
with reports_tab:
    show_reports()

with data_tab:
    st.subheader("Target distribution")
    st.caption("Frequent difficulty = often or always having trouble covering end-of-month expenses.")
    show_distribution(y)
    st.subheader("K-Means behavioral groups")
    group_counts = np.bincount(behavior_levels(x), minlength=3)
    st.dataframe(pd.DataFrame({"Mood influence group": ["Low", "Moderate", "High"],
                               "Respondents": group_counts}), hide_index=True, width="stretch")
    st.subheader("Survey response distribution")
    missing_inputs = int(survey[list(FEATURES)].isna().sum().sum())
    missing_outcomes = int(survey["end_month_struggle"].isna().sum())
    st.caption(f"{len(FEATURES)} inputs · {missing_inputs} missing answers · {missing_outcomes} missing outcomes")
    frequency_counts = {
        label: np.bincount(x[:, index], minlength=6)[1:]
        for index, (feature, label) in enumerate(zip(FEATURES, LABELS, strict=True))
        if feature != "budgeting_habit"
    }
    frequency_table = pd.DataFrame(frequency_counts, index=[item.capitalize() for item in FREQUENCY]).T
    st.dataframe(frequency_table.rename_axis("Survey question").reset_index(), hide_index=True, width="stretch")
    budget_counts = np.bincount(x[:, FEATURES.index("budgeting_habit")], minlength=4)[1:]
    st.dataframe(pd.DataFrame({"Budgeting habit": ["No budget", "Follow it sometimes", "Follow it consistently"],
                               "Respondents": budget_counts}), hide_index=True, width="stretch")

with performance_tab:
    st.subheader("Model comparison")
    model_names = (BASELINE, RAW, TREE, PRIMARY, UPDATED)
    with st.spinner("Evaluating the five folds…"):
        original_run = evaluate_split(x, y, 42, model_names)
    repeats = st.radio("Stratified 5-fold cross-validation", [1, 20], index=1,
                       format_func={1: "Single run (original split)", 20: "Mean across 20 runs"}.get,
                       horizontal=True)
    if repeats == 20:
        with st.spinner("Evaluating the repeated splits…"):
            evaluations = [original_run] + [evaluate_split(x, y, seed, model_names) for seed in range(43, 62)]
        summary = pd.concat([result[0] for result in evaluations]).groupby(level=0, sort=False).mean()
        st.caption("20 runs on the same 60 respondents. Scores and counts are averages per run.")
    else:
        evaluations = [original_run]
        summary = original_run[0]
        st.caption("48 training and 12 test responses per fold. Each respondent was tested once.")
    show_comparison(summary, len(y), int(y.sum()))
    st.download_button("Download results (CSV)", summary.round(2).to_csv(),
                       file_name=f"refd_5fold_{repeats}run_results.csv", mime="text/csv", on_click="ignore")
    for model_name in [UPDATED, TREE, PRIMARY, RAW, BASELINE]:
        st.subheader("Final model · XGBoost" if model_name == UPDATED else model_name)
        show_model_results(model_name, y, evaluations)


with feature_tab:
    st.subheader("Feature importance")
    st.caption(f"Mean normalized gain across {5 * len(evaluations)} training folds.")
    st.write("Primary XGBoost model")
    show_feature_gain(INDICATORS, np.mean([result[2] for result in evaluations], axis=0))
    st.write("Saving and purchase regret review")
    show_feature_gain(["Saving frequency", "Purchase regret"], np.mean([result[3] for result in evaluations], axis=0))


with user_tab:
    st.subheader("Financial behavior prediction")
    example = {'saving_frequency': 'rarely',
     'unplanned_purchase_frequency': 'often',
     'budgeting_habit': 'no_budget',
     'Discount_influence': 'always',
     'mood_influence': 'often',
     'mood_shopping_frequency': 'sometimes',
     'purchase_regret_frequency': 'always'}
    answer_labels = {"no_budget": "No budget", "budget_inconsistent": "Follow it sometimes",
                     "budget_followed": "Follow it consistently"}
    with st.form("prediction"):
        answers = {}
        for name, label in zip(FEATURES, LABELS, strict=True):
            options = BUDGET if name == "budgeting_habit" else FREQUENCY
            answers[name] = st.radio(label, options, index=options.index(example[name]), horizontal=True,
                                     format_func=lambda value: answer_labels.get(value, value.capitalize()))
        st.subheader("Seasonal offers")
        scope = st.radio("Offer dates", ["Presentation preview", "Active today"], horizontal=True,
                         help="Preview shows examples from different occasions. Active today uses the date in Riyadh.")
        purchase_type = st.selectbox("Planned purchase (optional)",
                                     ["All examples", *(o.store_type for o in CATALOG), "No purchase planned"])
        purchase_budget = st.number_input("Purchase budget (SAR, optional)", min_value=0.0,
                                          value=None, step=1.0, format="%.2f",
                                          help="Amount available for one purchase. Used to classify demonstration offers.")
        offline = st.checkbox("Use saved recommendations (offline)")
        submitted = st.form_submit_button("Predict")
    if submitted:
        with st.spinner("Preparing the result and recommendations…"):
            result = predict(answers)
            result["recommendations"] = recommendations(result, answers, offline=offline)
            result["purchase_budget"] = purchase_budget
            result["offer_category"] = None if purchase_type == "All examples" else purchase_type
            result["offer_date"] = riyadh_today() if scope == "Active today" else None
            st.session_state["personal_report_msa"] = result
    if "personal_report_msa" in st.session_state:
        result = st.session_state["personal_report_msa"]
        st.subheader("Prediction Result")
        st.write("Expected difficulty:", "Frequent" if result["spending"] else "Less frequent")
        st.write("K-Means mood influence group:", ["Low", "Moderate", "High"][result["behavior"]])
        st.write("Group:", result["group"])
        st.subheader("XGBoost scores")
        st.caption("Frequent difficulty if either score exceeds 0.50.")
        for label, field in [("Behavioral indicators", "xgboost_behavior_score"),
                             ("Saving and purchase regret", "xgboost_review_score")]:
            score = float(result[field])
            st.progress(score, text=f"{label} · {score:.1%}")
        st.subheader("Personalized recommendations")
        advice = result["recommendations"]
        if advice["source"] == "live_nemotron":
            st.caption("NVIDIA Nemotron 3 Ultra · Generated for this response")
        elif advice["source"] == "packaged_nemotron":
            status = advice.get("live_status")
            source = "NVIDIA Nemotron 3 Ultra · Saved recommendations"
            reasons = {"missing_key": "Live service is not configured", "rate": "Live service is busy",
                       "timeout": "Live service did not respond in time", "format": "Live response failed validation",
                       "network": "Connection failed", "busy": "Live service is busy",
                       "denied": "Request declined by the provider", "credits": "Insufficient service credits",
                       "provider": "Live service unavailable",
                       "key": "Live service authentication failed"}
            st.caption(f"{source} · {reasons[status]}" if status in reasons else source)
        for topic, tip in zip(("Expenses", "Budget", "Shopping"), advice["tips"], strict=True):
            st.markdown(f"**{topic}**")
            st.write(tip)
        st.subheader("عروض المناسبات التجريبية")
        budget, day = result.get("purchase_budget"), result.get("offer_date")
        offers = select_offers(budget, result.get("offer_category"), day)
        st.caption(offer_caption(budget, day))
        if offers:
            headings = "".join(f'<th scope="col">{col}</th>' for col in COLUMNS)
            rows = "".join("<tr>" + "".join(f"<td><bdi>{value}</bdi></td>" for value in row) + "</tr>"
                           for row in offer_rows(offers))
            st.html(f'<div dir="rtl"><table style="width:100%"><thead style="background:#135e40;color:white"><tr>{headings}</tr></thead>'
                    f'<tbody>{rows}</tbody></table></div>')
        st.caption(offer_note(offers))
        if result.get("pdf_layout") != REPORT_LAYOUT:
            result["pdf"] = prediction_pdf(result)
            result["pdf_layout"] = REPORT_LAYOUT
        st.download_button("Download report (PDF)", data=result["pdf"],
                           file_name=f"REFD-report-{result['group']}.pdf",
                           mime="application/pdf", on_click="ignore")
