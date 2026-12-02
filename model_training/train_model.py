"""Train and compare the case ranking models. Runs the same way locally and on Vertex AI.

What this script does, in order:
1. Load the cases and their true urgency labels from Parquet files.
2. Split the weeks by time: oldest 70% to train, next 15% to validate, newest 15% to test.
3. Train two models (XGBoost and LightGBM) and score every list with them
   and with the simple baseline rule.
4. Mark every sorted list with NDCG and other metrics (see ranking_metrics.py).
5. Check the ship gate on the test weeks (see ship_gate.py).
6. Save the XGBoost model and the reports to the output folder.

Run on your Mac:  python -m model_training.train_model
Choose folders:   python -m model_training.train_model --data-folder data/synthetic --output-folder models/local
On Vertex AI the output folder comes from AIP_MODEL_DIR, which Vertex AI sets.
Vertex AI mounts Cloud Storage at /gcs/<bucket>/, so plain file paths work there too.
"""

import argparse
import json
import os
import platform
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import xgboost as xgb

from case_ranking.build_features import FEATURE_NAMES, build_features
from model_training.ship_gate import ship_gate
from model_training.ranking_metrics import evaluate

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

# The project folder (two levels up from this file).
PROJECT_FOLDER = Path(__file__).resolve().parent.parent

# Share of weeks used for training and validation. The rest (15%) is for testing.
TRAIN_SHARE = 0.70
VALIDATION_SHARE = 0.15

# A fixed seed makes every run give the same result.
SEED = 42

# Settings for XGBoost.
XGBOOST_PARAMS = {
    "objective": "rank:ndcg",   # Learn the order of cases inside each ranking group.
    "eval_metric": "ndcg@10",   # Mark each list on its top 10 places.
    "eta": 0.05,                # Learning rate: each tree adds only a small step.
    "max_depth": 4,             # Each tree asks at most 4 questions in a row.
    "min_child_weight": 5,      # Do not make an end point from too few cases.
    "subsample": 0.8,           # Each tree sees a random 80% of the cases.
    "colsample_bytree": 0.8,    # Each tree sees a random 80% of the features.
    "seed": SEED,
}

# Settings for LightGBM (the comparison model). They mean the same as above.
LIGHTGBM_PARAMS = {
    "objective": "lambdarank",
    "metric": "ndcg",
    "ndcg_eval_at": [10],
    "learning_rate": 0.05,
    "num_leaves": 15,
    "min_data_in_leaf": 20,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "seed": SEED,
    "verbose": -1,              # Do not print training messages.
}

# Build at most 1,000 trees. Stop early if 50 trees in a row do not improve validation.
MAX_ROUNDS = 1000
EARLY_STOPPING_ROUNDS = 50


# ---------------------------------------------------------------------------
# Step 1: load the data
# ---------------------------------------------------------------------------

def load_snapshot(data_folder: Path, prefix: str = "") -> pd.DataFrame:
    """Read the cases and their outcomes, and join them into one table.

    The result has one row per case, with the true urgency label in "relevance_score".
    """
    cases = pd.read_parquet(data_folder / f"{prefix}cases.parquet")
    outcomes = pd.read_parquet(data_folder / f"{prefix}outcomes.parquet")

    # We only need the label from the outcomes table.
    labels = outcomes[["case_id", "relevance_score"]]

    # Join on case_id. validate="one_to_one" stops with an error if a case appears twice.
    data = cases.merge(labels, on="case_id", validate="one_to_one")

    # Sort so that all cases of one ranking group are next to each other.
    # XGBoost and LightGBM need this.
    data = data.sort_values(["snapshot_at", "ranking_group", "case_id"])
    data = data.reset_index(drop=True)
    return data


# ---------------------------------------------------------------------------
# Step 2: split by time
# ---------------------------------------------------------------------------

def split_by_time(data: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Split whole weeks: older weeks train, newer weeks test.

    A ranking group is one agent in one week, so a group never crosses two splits.
    """
    # All the Mondays in the data, oldest first.
    weeks = np.sort(data["snapshot_at"].unique())
    number_of_weeks = len(weeks)

    # Where each part ends. Example with 52 weeks: train = 36, validation = 8, test = 8.
    train_end = round(number_of_weeks * TRAIN_SHARE)
    validation_end = train_end + round(number_of_weeks * VALIDATION_SHARE)

    train_weeks = weeks[:train_end]
    validation_weeks = weeks[train_end:validation_end]
    test_weeks = weeks[validation_end:]

    # Keep only the rows whose week is in each list of weeks.
    train = data[data["snapshot_at"].isin(train_weeks)].reset_index(drop=True)
    validation = data[data["snapshot_at"].isin(validation_weeks)].reset_index(drop=True)
    test = data[data["snapshot_at"].isin(test_weeks)].reset_index(drop=True)

    return {"train": train, "validation": validation, "test": test}


# ---------------------------------------------------------------------------
# Step 3: the three ways to score cases
# ---------------------------------------------------------------------------

def baseline_scores(data: pd.DataFrame) -> np.ndarray:
    """The simple rule: nearest hard date first, then more missing documents first.

    Example: 2 days and 0 missing gives -2.0. 5 days and 3 missing gives -4.7.
    The minus sign makes fewer days give a higher score.
    Missing documents are at most 5, so dividing by 10 only breaks ties between equal dates.
    """
    days = data["days_to_nearest_hard_date"]
    missing = data["documents_missing_count"]
    scores = -days + missing / 10
    return scores.to_numpy()


def group_ids(data: pd.DataFrame) -> np.ndarray:
    """Give each ranking group a number: 0 for the first group, 1 for the next, and so on.

    XGBoost uses these numbers (called "qid") to know which cases compete in the same list.
    pd.factorize does the numbering in the order the groups appear in the rows.
    """
    numbers, _names = pd.factorize(data["ranking_group"])
    return numbers


def train_xgboost(train: pd.DataFrame, validation: pd.DataFrame) -> xgb.Booster:
    """Train the XGBoost ranker. The validation weeks decide when to stop adding trees."""
    # A DMatrix is XGBoost's own table format: features, labels and group numbers.
    train_matrix = xgb.DMatrix(
        build_features(train),
        label=train["relevance_score"],
        qid=group_ids(train),
    )
    validation_matrix = xgb.DMatrix(
        build_features(validation),
        label=validation["relevance_score"],
        qid=group_ids(validation),
    )

    model = xgb.train(
        XGBOOST_PARAMS,
        train_matrix,
        num_boost_round=MAX_ROUNDS,
        evals=[(validation_matrix, "validation")],
        early_stopping_rounds=EARLY_STOPPING_ROUNDS,
        verbose_eval=False,
    )
    return model


def xgboost_scores(model: xgb.Booster, data: pd.DataFrame) -> np.ndarray:
    """Score each case with XGBoost. Higher score = more urgent."""
    matrix = xgb.DMatrix(build_features(data))

    # Use only the trees up to the best one. best_iteration counts from 0, so add 1.
    number_of_trees = model.best_iteration + 1
    scores = model.predict(matrix, iteration_range=(0, number_of_trees))
    return scores


def train_lightgbm(train: pd.DataFrame, validation: pd.DataFrame) -> lgb.Booster:
    """Train the LightGBM ranker, the model we compare XGBoost against."""
    # LightGBM wants the size of each ranking group, in row order, instead of group numbers.
    train_group_sizes = train.groupby("ranking_group", sort=False).size().to_numpy()
    validation_group_sizes = validation.groupby("ranking_group", sort=False).size().to_numpy()

    train_set = lgb.Dataset(
        build_features(train),
        label=train["relevance_score"],
        group=train_group_sizes,
    )
    # reference=train_set makes LightGBM cut the validation features the same way as training.
    validation_set = lgb.Dataset(
        build_features(validation),
        label=validation["relevance_score"],
        group=validation_group_sizes,
        reference=train_set,
    )

    model = lgb.train(
        LIGHTGBM_PARAMS,
        train_set,
        num_boost_round=MAX_ROUNDS,
        valid_sets=[validation_set],
        callbacks=[lgb.early_stopping(EARLY_STOPPING_ROUNDS, verbose=False)],
    )
    return model


def lightgbm_scores(model: lgb.Booster, data: pd.DataFrame) -> np.ndarray:
    """Score each case with LightGBM, using only the trees up to the best one."""
    features = build_features(data)
    scores = model.predict(features, num_iteration=model.best_iteration)
    return scores


# ---------------------------------------------------------------------------
# Step 4: extra checks and explanations
# ---------------------------------------------------------------------------

def hidden_critical_top3_rate(data: pd.DataFrame, scores: np.ndarray) -> float:
    """Of the critical cases whose nearest date is more than 7 days away,
    what share is ranked in the top 3 of its list?

    The baseline rarely finds these "hidden" critical cases, because their date looks far away.
    """
    table = data[["ranking_group", "relevance_score", "days_to_nearest_hard_date"]].copy()

    # Rank inside each group: 1 = highest score. method="first" gives ties different ranks.
    score_series = pd.Series(scores)
    table["rank"] = score_series.groupby(table["ranking_group"]).rank(ascending=False, method="first")

    # Keep only the hidden critical cases.
    is_critical = table["relevance_score"] == 3
    date_is_far = table["days_to_nearest_hard_date"] > 7
    hidden_critical = table[is_critical & date_is_far]

    # Share of them that made the top 3.
    in_top_3 = hidden_critical["rank"] <= 3
    rate = float(in_top_3.mean())
    return round(rate, 4)


def effect_of(pair: tuple) -> float:
    """Used by sort() below: sort (feature name, value) pairs by their value."""
    feature_name, value = pair
    return value


def shap_values(model: xgb.Booster, data: pd.DataFrame) -> np.ndarray:
    """SHAP values: how much each feature pushed each case's score up or down.

    XGBoost calculates them itself when we ask for pred_contribs=True.
    The result has one row per case and one column per feature, plus a last column
    for the starting value ("bias"). A row adds up to that case's score.
    """
    matrix = xgb.DMatrix(build_features(data))
    number_of_trees = model.best_iteration + 1
    return model.predict(matrix, pred_contribs=True, iteration_range=(0, number_of_trees))


def shap_examples(model: xgb.Booster, test: pd.DataFrame, scores: np.ndarray, count: int = 3) -> list[dict]:
    """For the first few test lists, explain why the top case is on top.

    For each list we save the 3 features that pushed the top case up the most.
    """
    features = build_features(test)
    contributions = shap_values(model, test)
    group_of_each_row = test["ranking_group"].to_numpy()

    # The first few ranking groups in the test data.
    first_groups = test["ranking_group"].unique()[:count]

    examples = []
    for group_name in first_groups:
        # Find the row numbers of the cases in this group.
        rows_in_group = np.flatnonzero(group_of_each_row == group_name)

        # Find the row with the highest score in this group.
        top_row = rows_in_group[0]
        for row in rows_in_group:
            if scores[row] > scores[top_row]:
                top_row = row

        # Pair each feature name with its SHAP value. The last column is the bias, so skip it.
        feature_effects = []
        for column_number, feature_name in enumerate(FEATURE_NAMES):
            effect = contributions[top_row][column_number]
            feature_effects.append((feature_name, effect))

        # Sort from the biggest upward push to the smallest, and keep the top 3.
        feature_effects.sort(key=effect_of, reverse=True)
        top_three = feature_effects[:3]

        top_reasons = []
        for feature_name, effect in top_three:
            top_reasons.append({
                "feature": feature_name,
                "value": float(features.iloc[top_row][feature_name]),
                "shap": round(float(effect), 4),
            })

        examples.append({
            "case_id": test.loc[top_row, "case_id"],
            "ranking_group": group_name,
            "relevance_score": int(test.loc[top_row, "relevance_score"]),
            "top_reasons": top_reasons,
        })
    return examples


def mean_absolute_shap(model: xgb.Booster, data: pd.DataFrame) -> dict:
    """Overall feature importance: the average size of each feature's SHAP value.

    We use the size (absolute value), so a push down counts as much as a push up.
    """
    contributions = shap_values(model, data)
    contributions = contributions[:, :-1]  # Drop the last column (the bias).
    average_size = np.abs(contributions).mean(axis=0)

    # Pair names with values, then sort from most to least important.
    importance = []
    for column_number, feature_name in enumerate(FEATURE_NAMES):
        importance.append((feature_name, average_size[column_number]))
    importance.sort(key=effect_of, reverse=True)

    result = {}
    for feature_name, value in importance:
        result[feature_name] = round(float(value), 4)
    return result


# ---------------------------------------------------------------------------
# Step 5: where to save the results
# ---------------------------------------------------------------------------

def choose_output_folder(output_folder: str | None) -> Path:
    """Choose the output folder.

    1. If --output-folder was given, use it.
    2. Else, on Vertex AI, use AIP_MODEL_DIR. Vertex AI gives it as gs://bucket/path,
       and mounts the bucket at /gcs/bucket/path, so we change the start of the path.
    3. Else, use models/local in the project folder.
    """
    if output_folder:
        return Path(output_folder)

    vertex_model_folder = os.environ.get("AIP_MODEL_DIR")
    if vertex_model_folder:
        local_path = vertex_model_folder.replace("gs://", "/gcs/", 1)
        return Path(local_path)

    return PROJECT_FOLDER / "models" / "local"


# ---------------------------------------------------------------------------
# The main flow
# ---------------------------------------------------------------------------

def main() -> None:
    # Read the command line options.
    # argparse reads the options typed after the command, like --data-folder.
    parser = argparse.ArgumentParser(description="Train the case ranking models.")
    parser.add_argument("--data-folder", default=str(PROJECT_FOLDER / "data" / "synthetic"))
    parser.add_argument("--output-folder", default=None)
    options = parser.parse_args()

    data_folder = Path(options.data_folder)
    output_folder = choose_output_folder(options.output_folder)

    # 1. Load the main data and the golden set (2 extra weeks kept aside for a final check).
    data = load_snapshot(data_folder)
    golden = load_snapshot(data_folder, prefix="golden_")

    # 2. Split by time and print what each part holds.
    splits = split_by_time(data)
    train = splits["train"]
    validation = splits["validation"]
    test = splits["test"]

    for part_name, part in splits.items():
        number_of_cases = len(part)
        number_of_groups = part["ranking_group"].nunique()
        first_week = part["snapshot_at"].min().date()
        last_week = part["snapshot_at"].max().date()
        print(f"{part_name:<11} {number_of_cases:>5} cases, {number_of_groups:>3} groups, "
              f"{first_week} to {last_week}")

    # 3. Train both models.
    xgboost_model = train_xgboost(train, validation)
    lightgbm_model = train_lightgbm(train, validation)

    # 4. Score and mark every part with every model.
    parts_to_check = {"validation": validation, "test": test, "golden": golden}
    results = {}
    for model_name in ["baseline", "xgboost", "lightgbm"]:
        results[model_name] = {}

        for part_name, part in parts_to_check.items():
            if model_name == "baseline":
                part_scores = baseline_scores(part)
            elif model_name == "xgboost":
                part_scores = xgboost_scores(xgboost_model, part)
            else:
                part_scores = lightgbm_scores(lightgbm_model, part)

            metrics = evaluate(part["ranking_group"], part["relevance_score"], part_scores)
            metrics["hidden_critical_top3_rate"] = hidden_critical_top3_rate(part, part_scores)
            results[model_name][part_name] = metrics

    # 5. Ship gate: is XGBoost clearly better than the baseline on the test weeks?
    test_scores = xgboost_scores(xgboost_model, test)
    gate = ship_gate(test["ranking_group"], test["relevance_score"], baseline_scores(test), test_scores)

    ship_gate_report = {"compared": "xgboost vs baseline, test weeks"}
    for key, value in gate.items():
        ship_gate_report[key] = value

    # How many cases and groups each part had.
    data_summary = {}
    for part_name, part in [("train", train), ("validation", validation), ("test", test), ("golden", golden)]:
        data_summary[part_name] = {
            "cases": len(part),
            "groups": int(part["ranking_group"].nunique()),
        }

    # Everything we want to remember about this training run.
    report = {
        "model_version": "ranking-v1",
        "results": results,
        "ship_gate": ship_gate_report,
        "xgboost_best_iteration": int(xgboost_model.best_iteration),
        "lightgbm_best_iteration": int(lightgbm_model.best_iteration),
        "feature_importance_mean_abs_shap": mean_absolute_shap(xgboost_model, test),
        "data": data_summary,
        "params": {"xgboost": XGBOOST_PARAMS, "lightgbm": LIGHTGBM_PARAMS},
        "versions": {
            "python": platform.python_version(),
            "xgboost": xgb.__version__,
            "lightgbm": lgb.__version__,
            "pandas": pd.__version__,
        },
    }

    # 6. Save the model and the reports.
    output_folder.mkdir(parents=True, exist_ok=True)
    xgboost_model.save_model(output_folder / "model.json")

    metrics_text = json.dumps(report, indent=2)
    (output_folder / "metrics.json").write_text(metrics_text)

    features_text = json.dumps(FEATURE_NAMES, indent=2)
    (output_folder / "features.json").write_text(features_text)

    examples = shap_examples(xgboost_model, test, test_scores)
    examples_text = json.dumps(examples, indent=2)
    (output_folder / "shap_examples.json").write_text(examples_text)

    # 7. Print a short summary.
    print("\nTest results (NDCG@10 | NDCG@3 | P@3 | MRR | hidden critical in top 3):")
    for model_name in ["baseline", "xgboost", "lightgbm"]:
        marks = results[model_name]["test"]
        print(f"  {model_name:<9} {marks['ndcg_at_10']:.4f} | {marks['ndcg_at_3']:.4f} | "
              f"{marks['precision_at_3']:.4f} | {marks['mrr']:.4f} | {marks['hidden_critical_top3_rate']:.1%}")

    if gate["passed"]:
        gate_result = "PASSED"
    else:
        gate_result = "NOT PASSED"
    print(f"\nShip gate: gain {gate['gain']:+.4f}, closes {gate['gap_closed']:.0%} of the room (need 25%), "
          f"95% interval {gate['gain_95_interval']} (must be above 0) -> {gate_result}")
    print(f"Saved model and reports to {output_folder}")


if __name__ == "__main__":
    main()
