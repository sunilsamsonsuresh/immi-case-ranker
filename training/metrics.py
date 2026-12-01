"""Ranking metrics, computed per ranking group and then averaged.

A ranking group is one agent's open cases on one Monday. Inside a group we sort the
cases by model score (highest first) and ask: are the truly urgent cases near the top?

Labels are the 0 to 3 relevance scores. "Relevant" means label 2 or 3 (urgent or critical).
"""

import math

import numpy as np
import pandas as pd

RELEVANT_MIN_LABEL = 2


def labels_in_score_order(labels, scores) -> np.ndarray:
    """Labels sorted by score, highest score first. Ties keep the original order."""
    order = np.argsort(-np.asarray(scores, dtype=float), kind="stable")
    return np.asarray(labels)[order]


def dcg(ranked_labels, k: int) -> float:
    """Discounted cumulative gain: high labels near the top earn the most.

    Gain of a case = 2^label - 1, divided by log2(position + 1), with positions 1, 2, 3...
    """
    return sum((2 ** int(label) - 1) / math.log2(position + 2)
               for position, label in enumerate(ranked_labels[:k]))


def ndcg_at_k(labels, scores, k: int = 10):
    """DCG of our order divided by DCG of the perfect order. 1.0 means perfect.

    Returns None for a group with no label above 0: every order is equally good there.
    """
    ideal = dcg(sorted(labels, reverse=True), k)
    if ideal == 0:
        return None
    return dcg(labels_in_score_order(labels, scores), k) / ideal


def precision_at_k(labels, scores, k: int):
    """Share of the top k cases that are relevant. Uses min(k, group size) as the divisor."""
    top = labels_in_score_order(labels, scores)[:k]
    return float(np.mean(top >= RELEVANT_MIN_LABEL))


def reciprocal_rank(labels, scores):
    """1 / position of the first relevant case. None if the group has no relevant case."""
    ranked = labels_in_score_order(labels, scores)
    hits = np.flatnonzero(ranked >= RELEVANT_MIN_LABEL)
    return None if hits.size == 0 else 1.0 / (hits[0] + 1)


def evaluate(groups: pd.Series, labels: pd.Series, scores) -> dict:
    """Average each metric over all ranking groups where it is defined."""
    frame = pd.DataFrame({"group": groups.to_numpy(), "label": labels.to_numpy(),
                          "score": np.asarray(scores, dtype=float)})
    results = {"ndcg_at_10": [], "ndcg_at_3": [], "precision_at_10": [], "precision_at_3": [], "mrr": []}
    for _, group in frame.groupby("group", sort=False):
        group_labels, group_scores = group["label"].to_numpy(), group["score"].to_numpy()
        values = {
            "ndcg_at_10": ndcg_at_k(group_labels, group_scores, 10),
            "ndcg_at_3": ndcg_at_k(group_labels, group_scores, 3),
            "precision_at_10": precision_at_k(group_labels, group_scores, 10),
            "precision_at_3": precision_at_k(group_labels, group_scores, 3),
            "mrr": reciprocal_rank(group_labels, group_scores),
        }
        for name, value in values.items():
            if value is not None:
                results[name].append(value)
    summary = {name: round(float(np.mean(values)), 4) for name, values in results.items()}
    summary["groups"] = int(frame["group"].nunique())
    return summary
