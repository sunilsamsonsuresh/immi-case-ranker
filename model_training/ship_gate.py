"""The ship gate: decide if a new model is good enough to use instead of the current one.

The plan's first gate (+0.10 NDCG@10 over the baseline) could never pass: the baseline
already scores about 0.92, so even a perfect model gains at most about 0.08.

The relative gate has two conditions. Both must be true:
1. The model closes at least 25% of the room left between the baseline and a perfect score.
   Example: baseline 0.92, room 0.08. A model at 0.95 gains 0.03, which closes 37.5% of the room.
2. The gain is not luck. We resample the ranking lists 5,000 times (a bootstrap) and
   check that, in the worst 2.5% of resamples, the model still beats the baseline.

Phase 8 uses the same gate to compare v2 against v1.
"""

import numpy as np
import pandas as pd

from model_training.ranking_metrics import ndcg_at_k

# The new model must close at least 25% of the room to a perfect score.
MIN_GAP_CLOSED = 0.25

# How many times we resample the lists for the luck check.
BOOTSTRAP_SAMPLES = 5000

# A fixed seed makes the resampling give the same result every run.
SEED = 42


# ---- NDCG of each list ----

def ndcg_per_group(groups: pd.Series, labels: pd.Series, scores, k: int = 10) -> pd.Series:
    """NDCG@k for each ranking group, as a Series indexed by group name.

    Groups where every label is 0 are left out, because NDCG is not defined for them.
    """
    table = pd.DataFrame({
        "group": groups.to_numpy(),
        "label": labels.to_numpy(),
        "score": np.asarray(scores, dtype=float),
    })

    ndcg_by_group = {}
    for group_name, group in table.groupby("group", sort=False):
        value = ndcg_at_k(group["label"].to_numpy(), group["score"].to_numpy(), k)
        if value is not None:
            ndcg_by_group[group_name] = value

    return pd.Series(ndcg_by_group)


# ---- The gate itself ----

def ship_gate(groups: pd.Series, labels: pd.Series, current_scores, new_scores) -> dict:
    """Compare a new model against the current ranker on the same lists."""
    # NDCG of each list, sorted by the current ranker and by the new model.
    current_ndcg = ndcg_per_group(groups, labels, current_scores)
    new_ndcg = ndcg_per_group(groups, labels, new_scores)

    # The gain on each list. Both Series have the same group names, so they line up.
    gains = (new_ndcg - current_ndcg).to_numpy()
    average_gain = gains.mean()

    # Condition 1: what share of the room to a perfect score (1.0) did we close?
    room = 1.0 - current_ndcg.mean()
    if room > 0:
        gap_closed = average_gain / room
    else:
        gap_closed = 0.0

    # Condition 2: the bootstrap luck check.
    # Each resample picks len(gains) lists at random, with repeats allowed,
    # and takes the average gain. We do this 5,000 times in one step:
    # rng.choice builds a table of 5,000 rows, and .mean(axis=1) averages each row.
    rng = np.random.default_rng(SEED)
    resampled_gains = rng.choice(gains, size=(BOOTSTRAP_SAMPLES, len(gains)))
    resampled_averages = resampled_gains.mean(axis=1)

    # The middle 95% of the resampled averages.
    lower, upper = np.percentile(resampled_averages, [2.5, 97.5])

    closes_enough_room = gap_closed >= MIN_GAP_CLOSED
    gain_is_not_luck = lower > 0
    passed = bool(closes_enough_room and gain_is_not_luck)

    return {
        "rule": f"closes >= {MIN_GAP_CLOSED:.0%} of the room to a perfect NDCG@10, "
                "and the 95% bootstrap interval of the gain is above 0",
        "current_ndcg_at_10": round(float(current_ndcg.mean()), 4),
        "new_ndcg_at_10": round(float(new_ndcg.mean()), 4),
        "gain": round(float(average_gain), 4),
        "gap_closed": round(float(gap_closed), 4),
        "gain_95_interval": [round(float(lower), 4), round(float(upper), 4)],
        "lists_compared": int(len(gains)),
        "passed": passed,
    }
