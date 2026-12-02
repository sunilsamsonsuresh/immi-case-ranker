"""Tests for model_training/: the metrics, the baseline rule, the time split and the ship gate."""

import math

import pandas as pd
import pytest

from fake_data.make_fake_cases import MAIN_FIRST_MONDAY, generate_dataset
from model_training.ranking_metrics import dcg, ndcg_at_k, precision_at_k, reciprocal_rank
from model_training.ship_gate import ship_gate
from model_training.train_model import baseline_scores, split_by_time


# ---- Metrics, checked against examples worked out by hand ----

def test_ndcg_hand_worked_example():
    # Labels [3, 0, 2] in score order. Gains: 2^3-1=7, 0, 2^2-1=3.
    # DCG = 7/log2(2) + 0/log2(3) + 3/log2(4) = 7 + 0 + 1.5 = 8.5
    # Perfect order [3, 2, 0]: 7/1 + 3/log2(3) + 0 = 7 + 1.8928 = 8.8928
    labels = [3, 0, 2]
    scores = [0.9, 0.5, 0.1]
    assert dcg([3, 0, 2], 10) == pytest.approx(8.5)

    perfect_coins = 7 + 3 / math.log2(3)
    assert ndcg_at_k(labels, scores) == pytest.approx(8.5 / perfect_coins)


def test_ndcg_perfect_and_undefined():
    assert ndcg_at_k([3, 2, 0], [3, 2, 1]) == pytest.approx(1.0)
    # No urgent case: every order is equally good, so NDCG is not defined.
    assert ndcg_at_k([0, 0, 0], [3, 2, 1]) is None


def test_precision_and_reciprocal_rank():
    # Score order of the labels: 0, 3, 1, 2
    labels = [0, 3, 1, 2]
    scores = [0.9, 0.8, 0.7, 0.1]
    assert precision_at_k(labels, scores, 3) == pytest.approx(1 / 3)
    assert reciprocal_rank(labels, scores) == pytest.approx(1 / 2)
    assert reciprocal_rank([0, 1], [1, 2]) is None


# ---- The baseline rule ----

def test_baseline_sorts_by_date_then_missing_documents():
    cases = pd.DataFrame({
        "days_to_nearest_hard_date": [5, 2, 5],
        "documents_missing_count": [0, 0, 3],
    })
    scores = baseline_scores(cases)

    # argsort of the negative scores gives the row numbers from highest score to lowest.
    order = (-scores).argsort()

    # 2 days first, then 5 days with 3 missing, then 5 days with 0 missing.
    assert list(order) == [1, 2, 0]


# ---- The time split ----

@pytest.fixture(scope="module")
def small_data():
    """300 fake cases over 20 weeks, with their labels, sorted by week."""
    cases, outcomes = generate_dataset(300, MAIN_FIRST_MONDAY, 20, seed=3, id_prefix="T")
    cases_table = pd.DataFrame(cases)
    labels_table = pd.DataFrame(outcomes)[["case_id", "relevance_score"]]
    data = cases_table.merge(labels_table, on="case_id")
    data = data.sort_values(["snapshot_at", "ranking_group"])
    return data.reset_index(drop=True)


def test_split_is_by_time_and_keeps_groups_whole(small_data):
    splits = split_by_time(small_data)
    train = splits["train"]
    validation = splits["validation"]
    test = splits["test"]

    # Every train week is before every validation week, and so on.
    assert train["snapshot_at"].max() < validation["snapshot_at"].min()
    assert validation["snapshot_at"].max() < test["snapshot_at"].min()

    # No ranking group is split between two parts.
    train_groups = set(train["ranking_group"])
    validation_groups = set(validation["ranking_group"])
    test_groups = set(test["ranking_group"])
    assert len(train_groups & validation_groups) == 0
    assert len(validation_groups & test_groups) == 0

    # No case is lost.
    assert len(train) + len(validation) + len(test) == len(small_data)


# ---- The ship gate ----

# Two lists, each with one critical case (label 3) and one low case (label 0).
GATE_GROUPS = pd.Series(["L1", "L1", "L2", "L2"])
GATE_LABELS = pd.Series([3, 0, 3, 0])
WRONG_ORDER = [0.0, 1.0, 0.0, 1.0]  # Low case on top in both lists.
RIGHT_ORDER = [1.0, 0.0, 1.0, 0.0]  # Critical case on top in both lists.


def test_gate_passes_when_new_model_fixes_the_order():
    # Wrong order NDCG = (0 + 7/log2(3)) / 7 = 0.6309. Right order = 1.0.
    # Gain 0.3691 = all of the room, so gap closed = 100%.
    gate = ship_gate(GATE_GROUPS, GATE_LABELS, WRONG_ORDER, RIGHT_ORDER)
    assert gate["current_ndcg_at_10"] == pytest.approx(0.6309, abs=1e-4)
    assert gate["gap_closed"] == pytest.approx(1.0)
    assert gate["passed"] is True


def test_gate_fails_when_there_is_no_gain():
    gate = ship_gate(GATE_GROUPS, GATE_LABELS, WRONG_ORDER, WRONG_ORDER)
    assert gate["passed"] is False


def test_gate_fails_when_new_model_is_worse():
    gate = ship_gate(GATE_GROUPS, GATE_LABELS, RIGHT_ORDER, WRONG_ORDER)
    assert gate["gain"] < 0
    assert gate["passed"] is False
