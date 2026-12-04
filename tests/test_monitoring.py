"""Tests for the drift check in monitoring/. They never call BigQuery."""

import numpy as np
import pandas as pd

from case_ranking.build_features import FEATURE_NAMES
from monitoring.check_drift import compare_with_training, group_shares, overall_status, psi, status_of
from monitoring.make_training_profile import profile_of_feature


# ---- The small building blocks, with answers worked out by hand ----

def test_group_shares_counts_values_between_edges():
    # Below 5: 1 and 2. 5 or more: 8 and 9.
    assert group_shares(np.array([1, 2, 8, 9]), [5.0]) == [0.5, 0.5]


def test_psi_of_the_same_shares_is_zero():
    assert psi([0.5, 0.5], [0.5, 0.5]) == 0.0


def test_psi_of_a_big_change():
    # (0.9 - 0.5) * ln(0.9 / 0.5) + (0.1 - 0.5) * ln(0.1 / 0.5)
    # = 0.4 * 0.5878 + (-0.4) * (-1.6094) = 0.2351 + 0.6438 = 0.8789
    assert round(psi([0.5, 0.5], [0.9, 0.1]), 4) == 0.8789


def test_psi_does_not_break_on_an_empty_group():
    # A share of 0 would mean ln(0). The check uses a tiny share instead.
    assert psi([0.5, 0.5], [1.0, 0.0]) > 0.25


def test_status_limits():
    assert status_of(0.05) == "ok"
    assert status_of(0.10) == "watch"
    assert status_of(0.25) == "drift"


def test_profile_of_a_yes_no_feature_uses_only_0_and_1():
    # 0 or 1 values: every cut point is 0 or 1, so only those stay.
    profile = profile_of_feature(np.array([0, 0, 0, 1, 1, 0, 0, 1, 0, 0]))
    assert profile["edges"] == [0.0, 1.0]
    assert round(sum(profile["training_shares"]), 6) == 1.0


# ---- The whole comparison ----

def make_profile(training: pd.DataFrame) -> dict:
    profile = {"features": {}}
    for feature_name in FEATURE_NAMES:
        profile["features"][feature_name] = profile_of_feature(training[feature_name].to_numpy())
    return profile


def random_cases(seed: int, days_shift: float) -> pd.DataFrame:
    """500 made-up cases. days_shift moves days_to_nearest_hard_date to make drift."""
    generator = np.random.default_rng(seed)
    table = pd.DataFrame()
    for feature_name in FEATURE_NAMES:
        table[feature_name] = generator.normal(20, 5, 500)
    table["days_to_nearest_hard_date"] = table["days_to_nearest_hard_date"] + days_shift
    return table


def test_same_kind_of_cases_give_ok():
    profile = make_profile(random_cases(seed=1, days_shift=0))
    results = compare_with_training(profile, random_cases(seed=2, days_shift=0))
    assert overall_status(results) == "ok"


def test_shifted_cases_give_drift_on_that_feature_only():
    profile = make_profile(random_cases(seed=1, days_shift=0))
    # This week, hard dates are 15 days closer than in training.
    results = compare_with_training(profile, random_cases(seed=2, days_shift=-15))

    assert overall_status(results) == "drift"
    for result in results:
        if result["feature"] == "days_to_nearest_hard_date":
            assert result["status"] == "drift"
        else:
            assert result["status"] == "ok"
