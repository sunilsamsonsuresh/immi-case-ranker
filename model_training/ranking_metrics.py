"""Ranking metrics: the marks that say how good a sorted list of cases is (NDCG and others).

A ranking group is one agent's open cases on one Monday. Inside a group we sort the
cases by model score (highest first) and ask: are the truly urgent cases near the top?

Labels are the 0 to 3 relevance scores. "Relevant" means label 2 or 3 (urgent or critical).

See docs/HOW_RANKING_WORKS.md for a worked example of NDCG.
"""

import math

import numpy as np
import pandas as pd

# A case counts as "relevant" (urgent or critical) when its label is 2 or more.
RELEVANT_MIN_LABEL = 2


# ---- Sort the labels by score ----

def labels_in_score_order(labels, scores) -> np.ndarray:
    """Return the labels sorted by score, highest score first.

    Example: labels [3, 0, 2] with scores [0.1, 0.9, 0.5] gives [0, 2, 3].
    When two scores are equal, the case that came first stays first ("stable" sort).
    """
    labels = np.asarray(labels)
    scores = np.asarray(scores, dtype=float)

    # argsort gives the row positions in sorted order. Sorting -scores puts the highest first.
    order = np.argsort(-scores, kind="stable")
    return labels[order]


# ---- The metrics for one list ----

def dcg(ranked_labels, k: int) -> float:
    """Discounted cumulative gain: the "coins" a sorted list earns in its top k places.

    Each case is worth 2^label - 1 coins (label 3 = 7, label 2 = 3, label 1 = 1, label 0 = 0).
    A case at place p keeps 1 / log2(p + 1) of its coins: place 1 keeps 100%, place 2 keeps 63%,
    place 3 keeps 50%, and so on.
    """
    total = 0.0
    top_labels = ranked_labels[:k]

    # enumerate counts from 0, so the first place has index 0 and place number 1.
    for index, label in enumerate(top_labels):
        place = index + 1
        coins = 2 ** int(label) - 1
        # Dividing by log2(place + 1) is the same as keeping 1 / log2(place + 1) of the coins.
        coins_kept = coins / math.log2(place + 1)
        total = total + coins_kept
    return total


def ndcg_at_k(labels, scores, k: int = 10):
    """NDCG: the coins our order earned, divided by the coins the perfect order would earn.

    1.0 means a perfect order. Returns None for a group where every label is 0,
    because then every order is equally good and there is nothing to mark.
    """
    # The perfect order: highest labels first.
    perfect_order = sorted(labels, reverse=True)
    perfect_coins = dcg(perfect_order, k)
    if perfect_coins == 0:
        return None

    our_order = labels_in_score_order(labels, scores)
    our_coins = dcg(our_order, k)
    return our_coins / perfect_coins


def precision_at_k(labels, scores, k: int):
    """Share of the top k cases that are relevant.

    Example: top 3 labels [3, 0, 2] gives 2 relevant out of 3 = 0.67.
    If the group has fewer than k cases, we divide by the group size instead.
    """
    top_labels = labels_in_score_order(labels, scores)[:k]
    is_relevant = top_labels >= RELEVANT_MIN_LABEL
    return float(np.mean(is_relevant))


def reciprocal_rank(labels, scores):
    """1 divided by the place of the first relevant case.

    Example: the first relevant case is in place 2, so the result is 1/2 = 0.5.
    Returns None if the group has no relevant case.
    """
    ranked_labels = labels_in_score_order(labels, scores)
    for index, label in enumerate(ranked_labels):
        if label >= RELEVANT_MIN_LABEL:
            place = index + 1
            return 1.0 / place
    return None


# ---- The metrics for many lists, averaged ----

def evaluate(groups: pd.Series, labels: pd.Series, scores) -> dict:
    """Calculate every metric for every ranking group, then average each metric.

    A group is left out of a metric's average when that metric is None for it.
    """
    table = pd.DataFrame({
        "group": groups.to_numpy(),
        "label": labels.to_numpy(),
        "score": np.asarray(scores, dtype=float),
    })

    # One list of values per metric. Each group adds one value to each list.
    values_per_metric = {
        "ndcg_at_10": [],
        "ndcg_at_3": [],
        "precision_at_10": [],
        "precision_at_3": [],
        "mrr": [],
    }

    # groupby splits the table into one small table per ranking group.
    # sort=False keeps the groups in the order they appear.
    for _group_name, group in table.groupby("group", sort=False):
        group_labels = group["label"].to_numpy()
        group_scores = group["score"].to_numpy()

        group_values = {
            "ndcg_at_10": ndcg_at_k(group_labels, group_scores, 10),
            "ndcg_at_3": ndcg_at_k(group_labels, group_scores, 3),
            "precision_at_10": precision_at_k(group_labels, group_scores, 10),
            "precision_at_3": precision_at_k(group_labels, group_scores, 3),
            "mrr": reciprocal_rank(group_labels, group_scores),
        }
        for metric_name, value in group_values.items():
            if value is not None:
                values_per_metric[metric_name].append(value)

    # Average each metric over the groups.
    summary = {}
    for metric_name, values in values_per_metric.items():
        average = float(np.mean(values))
        summary[metric_name] = round(average, 4)

    summary["groups"] = int(table["group"].nunique())
    return summary
