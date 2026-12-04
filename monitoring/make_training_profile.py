"""Save a "normal picture" of the training data, for the drift check to compare against.

For each of the 22 features, the profile stores:
- edges: the cut points that split the training values into about 10 equal groups,
- training_shares: the share of training cases in each group (they add up to 1).

Example for days_to_nearest_hard_date (shortened):
    edges           = [3, 7, 12, 20, ...]
    training_shares = [0.10, 0.11, 0.09, 0.10, ...]
    Meaning: 10% of training cases had fewer than 3 days, 11% had 3 to 6 days, and so on.

Run it once per trained model, from the project folder:
    python -m monitoring.make_training_profile
It writes monitoring/training_profile_run-001.json. That file goes into git.
"""

import json
from pathlib import Path

import numpy as np

from case_ranking.build_features import FEATURE_NAMES, build_features
from monitoring.check_drift import group_shares
from model_training.train_model import PROJECT_FOLDER, load_snapshot, split_by_time

# ---- Settings ----

# The model this profile belongs to. Its training data is the same as for run-001.
MODEL_VERSION = "run-001"

# The training data on the Mac (the same files as data/v1 in the bucket).
DATA_FOLDER = PROJECT_FOLDER / "data" / "synthetic"

# Where the profile is saved.
PROFILE_PATH = PROJECT_FOLDER / "monitoring" / f"training_profile_{MODEL_VERSION}.json"

# Cut points at 10%, 20%, ... 90% of the training values: about 10 groups per feature.
CUT_POINT_SHARES = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


# ---- Step 1: the cut points of one feature ----

def profile_of_feature(values: np.ndarray) -> dict:
    """Find the cut points of one feature, and the share of training cases between them."""
    # method="lower" picks real values from the data as cut points (for example 0 or 1),
    # instead of values in between (for example 0.3), which no case can have.
    cut_points = np.quantile(values, CUT_POINT_SHARES, method="lower")

    # A feature with few values (for example 0 or 1) gives the same cut point many times.
    # np.unique keeps each cut point once.
    edges = []
    for cut_point in np.unique(cut_points):
        edges.append(float(cut_point))

    return {"edges": edges, "training_shares": group_shares(values, edges)}


# ---- Step 2: build and save the profile ----

def main() -> None:
    # Use only the training weeks: these are the cases the model learned from.
    data = load_snapshot(DATA_FOLDER)
    train = split_by_time(data)["train"]
    features = build_features(train)
    print(f"Training cases: {len(features)}")

    profile = {"model_version": MODEL_VERSION, "training_cases": len(features), "features": {}}
    for feature_name in FEATURE_NAMES:
        values = features[feature_name].to_numpy()
        profile["features"][feature_name] = profile_of_feature(values)

    # indent=2 makes the file easy to read in git.
    PROFILE_PATH.write_text(json.dumps(profile, indent=2))
    print(f"Saved {PROFILE_PATH}")


if __name__ == "__main__":
    main()
