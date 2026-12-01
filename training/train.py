"""Train and compare the case ranking models. Runs the same way locally and on Vertex AI.

Main flow:
1. Load cases and outcomes from a data snapshot (Parquet files).
2. Build the 22 features and split by time: oldest 70% of weeks to train,
   next 15% to validate (early stopping, model choice), newest 15% to test.
3. Score three rankers: the baseline rule, XGBoost and LightGBM.
4. Check the ship gate on test (see training/gate.py): XGBoost must close at least 25%
   of the room between the baseline and a perfect score, and the gain must not be luck.
5. Save the XGBoost model, the metrics and SHAP examples to the output folder.

Local run:   python -m training.train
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

from ranking.features import FEATURE_NAMES, build_features
from training.gate import ship_gate
from training.metrics import evaluate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TRAIN_SHARE, VALIDATION_SHARE = 0.70, 0.15
SEED = 42

XGBOOST_PARAMS = {
    "objective": "rank:ndcg",  # Learn the order inside each ranking group.
    "eval_metric": "ndcg@10",
    "eta": 0.05, "max_depth": 4, "min_child_weight": 5,
    "subsample": 0.8, "colsample_bytree": 0.8, "seed": SEED,
}
LIGHTGBM_PARAMS = {
    "objective": "lambdarank", "metric": "ndcg", "ndcg_eval_at": [10],
    "learning_rate": 0.05, "num_leaves": 15, "min_data_in_leaf": 20,
    "feature_fraction": 0.8, "bagging_fraction": 0.8, "bagging_freq": 1,
    "seed": SEED, "verbose": -1,
}
MAX_ROUNDS, EARLY_STOPPING_ROUNDS = 1000, 50


def load_snapshot(data_dir: Path, prefix: str = "") -> pd.DataFrame:
    """Join cases with their outcomes. Rows are sorted so each ranking group is contiguous."""
    cases = pd.read_parquet(data_dir / f"{prefix}cases.parquet")
    outcomes = pd.read_parquet(data_dir / f"{prefix}outcomes.parquet")
    data = cases.merge(outcomes[["case_id", "relevance_score"]], on="case_id", validate="one_to_one")
    return data.sort_values(["snapshot_at", "ranking_group", "case_id"]).reset_index(drop=True)


def split_by_time(data: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Split whole weeks: older weeks train, newer weeks test. Groups never cross a split."""
    weeks = np.sort(data["snapshot_at"].unique())
    train_end = round(len(weeks) * TRAIN_SHARE)
    validation_end = train_end + round(len(weeks) * VALIDATION_SHARE)
    parts = {"train": weeks[:train_end], "validation": weeks[train_end:validation_end],
             "test": weeks[validation_end:]}
    return {name: data[data["snapshot_at"].isin(part_weeks)].reset_index(drop=True)
            for name, part_weeks in parts.items()}


def baseline_scores(data: pd.DataFrame) -> np.ndarray:
    """Plan baseline: nearest hard date first, then more missing documents first.

    Missing documents are at most 5, so dividing by 10 only breaks ties between equal dates.
    """
    return (-data["days_to_nearest_hard_date"] + data["documents_missing_count"] / 10).to_numpy()


def group_ids(data: pd.DataFrame) -> np.ndarray:
    """A number per ranking group, increasing down the rows, as XGBoost requires."""
    return pd.factorize(data["ranking_group"])[0]


def train_xgboost(train: pd.DataFrame, validation: pd.DataFrame) -> xgb.Booster:
    train_matrix = xgb.DMatrix(build_features(train), label=train["relevance_score"], qid=group_ids(train))
    validation_matrix = xgb.DMatrix(build_features(validation), label=validation["relevance_score"],
                                    qid=group_ids(validation))
    return xgb.train(XGBOOST_PARAMS, train_matrix, num_boost_round=MAX_ROUNDS,
                     evals=[(validation_matrix, "validation")],
                     early_stopping_rounds=EARLY_STOPPING_ROUNDS, verbose_eval=False)


def xgboost_scores(model: xgb.Booster, data: pd.DataFrame) -> np.ndarray:
    matrix = xgb.DMatrix(build_features(data))
    return model.predict(matrix, iteration_range=(0, model.best_iteration + 1))


def train_lightgbm(train: pd.DataFrame, validation: pd.DataFrame) -> lgb.Booster:
    def dataset(data, reference=None):
        sizes = data.groupby("ranking_group", sort=False).size().to_numpy()
        return lgb.Dataset(build_features(data), label=data["relevance_score"], group=sizes,
                           reference=reference)

    train_set = dataset(train)
    return lgb.train(LIGHTGBM_PARAMS, train_set, num_boost_round=MAX_ROUNDS,
                     valid_sets=[dataset(validation, reference=train_set)],
                     callbacks=[lgb.early_stopping(EARLY_STOPPING_ROUNDS, verbose=False)])


def hidden_critical_top3_rate(data: pd.DataFrame, scores: np.ndarray) -> float:
    """Of the critical cases whose nearest date is more than 7 days away,
    how many are ranked in the top 3 of their group? The baseline rarely finds these."""
    frame = data[["ranking_group", "relevance_score", "days_to_nearest_hard_date"]].copy()
    frame["rank"] = pd.Series(scores).groupby(frame["ranking_group"]).rank(ascending=False, method="first")
    hidden = frame[(frame["relevance_score"] == 3) & (frame["days_to_nearest_hard_date"] > 7)]
    return round(float((hidden["rank"] <= 3).mean()), 4)


def shap_examples(model: xgb.Booster, test: pd.DataFrame, scores: np.ndarray, count: int = 3) -> list[dict]:
    """SHAP values: how much each feature pushed one case's score up or down.

    XGBoost computes them itself (pred_contribs=True), using the TreeSHAP method.
    We show the top-ranked case of the first few test groups.
    """
    features = build_features(test)
    contributions = model.predict(xgb.DMatrix(features), pred_contribs=True,
                                  iteration_range=(0, model.best_iteration + 1))
    examples = []
    for group_name in test["ranking_group"].unique()[:count]:
        rows = np.flatnonzero(test["ranking_group"].to_numpy() == group_name)
        top_row = rows[np.argmax(scores[rows])]
        feature_effects = dict(zip(FEATURE_NAMES, contributions[top_row][:-1]))  # Last column is the bias.
        top_three = sorted(feature_effects.items(), key=lambda item: item[1], reverse=True)[:3]
        examples.append({
            "case_id": test.loc[top_row, "case_id"],
            "ranking_group": group_name,
            "relevance_score": int(test.loc[top_row, "relevance_score"]),
            "top_reasons": [{"feature": name, "value": float(features.iloc[top_row][name]),
                             "shap": round(float(effect), 4)} for name, effect in top_three],
        })
    return examples


def mean_absolute_shap(model: xgb.Booster, data: pd.DataFrame) -> dict:
    """Average size of each feature's effect: a global feature importance."""
    contributions = model.predict(xgb.DMatrix(build_features(data)), pred_contribs=True,
                                  iteration_range=(0, model.best_iteration + 1))[:, :-1]
    importance = dict(zip(FEATURE_NAMES, np.abs(contributions).mean(axis=0)))
    return {name: round(float(value), 4) for name, value in sorted(importance.items(), key=lambda i: -i[1])}


def resolve_output_dir(output_dir: str | None) -> Path:
    if output_dir:
        return Path(output_dir)
    vertex_model_dir = os.environ.get("AIP_MODEL_DIR")  # Set by Vertex AI, as gs://bucket/path
    if vertex_model_dir:
        return Path(vertex_model_dir.replace("gs://", "/gcs/", 1))
    return PROJECT_ROOT / "models" / "local"


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the case ranking models.")
    parser.add_argument("--data-dir", default=str(PROJECT_ROOT / "data" / "synthetic"))
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()
    data_dir, output_dir = Path(args.data_dir), resolve_output_dir(args.output_dir)

    data = load_snapshot(data_dir)
    golden = load_snapshot(data_dir, prefix="golden_")
    splits = split_by_time(data)
    for name, part in splits.items():
        print(f"{name:<11} {len(part):>5} cases, {part['ranking_group'].nunique():>3} groups, "
              f"{part['snapshot_at'].min().date()} to {part['snapshot_at'].max().date()}")

    xgboost_model = train_xgboost(splits["train"], splits["validation"])
    lightgbm_model = train_lightgbm(splits["train"], splits["validation"])
    scorers = {
        "baseline": baseline_scores,
        "xgboost": lambda part: xgboost_scores(xgboost_model, part),
        "lightgbm": lambda part: lightgbm_model.predict(build_features(part),
                                                        num_iteration=lightgbm_model.best_iteration),
    }

    results = {}
    for model_name, score in scorers.items():
        results[model_name] = {}
        for part_name, part in [("validation", splits["validation"]), ("test", splits["test"]), ("golden", golden)]:
            part_scores = score(part)
            metrics = evaluate(part["ranking_group"], part["relevance_score"], part_scores)
            metrics["hidden_critical_top3_rate"] = hidden_critical_top3_rate(part, part_scores)
            results[model_name][part_name] = metrics

    test = splits["test"]
    test_scores = xgboost_scores(xgboost_model, test)
    gate = ship_gate(test["ranking_group"], test["relevance_score"], baseline_scores(test), test_scores)

    report = {
        "model_version": "ranking-v1",
        "results": results,
        "ship_gate": {"compared": "xgboost vs baseline, test weeks", **gate},
        "xgboost_best_iteration": int(xgboost_model.best_iteration),
        "lightgbm_best_iteration": int(lightgbm_model.best_iteration),
        "feature_importance_mean_abs_shap": mean_absolute_shap(xgboost_model, splits["test"]),
        "data": {name: {"cases": len(part), "groups": int(part["ranking_group"].nunique())}
                 for name, part in {**splits, "golden": golden}.items()},
        "params": {"xgboost": XGBOOST_PARAMS, "lightgbm": LIGHTGBM_PARAMS},
        "versions": {"python": platform.python_version(), "xgboost": xgb.__version__,
                     "lightgbm": lgb.__version__, "pandas": pd.__version__},
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    xgboost_model.save_model(output_dir / "model.json")
    (output_dir / "metrics.json").write_text(json.dumps(report, indent=2))
    (output_dir / "features.json").write_text(json.dumps(FEATURE_NAMES, indent=2))
    (output_dir / "shap_examples.json").write_text(
        json.dumps(shap_examples(xgboost_model, splits["test"], test_scores), indent=2))

    print("\nTest results (NDCG@10 | NDCG@3 | P@3 | MRR | hidden critical in top 3):")
    for model_name in scorers:
        m = results[model_name]["test"]
        print(f"  {model_name:<9} {m['ndcg_at_10']:.4f} | {m['ndcg_at_3']:.4f} | {m['precision_at_3']:.4f} | "
              f"{m['mrr']:.4f} | {m['hidden_critical_top3_rate']:.1%}")
    print(f"\nShip gate: gain {gate['gain']:+.4f}, closes {gate['gap_closed']:.0%} of the room (need 25%), "
          f"95% interval {gate['gain_95_interval']} (must be above 0) -> "
          f"{'PASSED' if gate['passed'] else 'NOT PASSED'}")
    print(f"Saved model and reports to {output_dir}")


if __name__ == "__main__":
    main()
