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

from training.metrics import ndcg_at_k

MIN_GAP_CLOSED = 0.25
BOOTSTRAP_SAMPLES = 5000
SEED = 42


def ndcg_per_group(groups: pd.Series, labels: pd.Series, scores, k: int = 10) -> pd.Series:
    """NDCG@k for each ranking group. Groups with no urgent case are left out."""
    frame = pd.DataFrame({"group": groups.to_numpy(), "label": labels.to_numpy(),
                          "score": np.asarray(scores, dtype=float)})
    values = {name: ndcg_at_k(g["label"].to_numpy(), g["score"].to_numpy(), k)
              for name, g in frame.groupby("group", sort=False)}
    return pd.Series({name: value for name, value in values.items() if value is not None})


def ship_gate(groups: pd.Series, labels: pd.Series, current_scores, new_scores) -> dict:
    """Compare a new model against the current ranker on the same lists."""
    current = ndcg_per_group(groups, labels, current_scores)
    new = ndcg_per_group(groups, labels, new_scores)
    gains = (new - current).to_numpy()  # One gain per ranking list.

    room = 1.0 - current.mean()
    gap_closed = gains.mean() / room if room > 0 else 0.0

    rng = np.random.default_rng(SEED)
    resampled_means = rng.choice(gains, size=(BOOTSTRAP_SAMPLES, len(gains))).mean(axis=1)
    lower, upper = np.percentile(resampled_means, [2.5, 97.5])

    passed = bool(gap_closed >= MIN_GAP_CLOSED and lower > 0)
    return {
        "rule": f"closes >= {MIN_GAP_CLOSED:.0%} of the room to a perfect NDCG@10, "
                "and the 95% bootstrap interval of the gain is above 0",
        "current_ndcg_at_10": round(float(current.mean()), 4),
        "new_ndcg_at_10": round(float(new.mean()), 4),
        "gain": round(float(gains.mean()), 4),
        "gap_closed": round(float(gap_closed), 4),
        "gain_95_interval": [round(float(lower), 4), round(float(upper), 4)],
        "lists_compared": int(len(gains)),
        "passed": passed,
    }
