# How the Ranking Works — Explained Simply

This guide explains, in plain words, how the project decides which immigration case an agent should work on first, and how we check that the model does this well.

You do not need any maths or machine learning knowledge to read it. Every step has a simple picture first, then a small real example from this project.

---

## 1. The problem

Every Monday, each agent has a list of open cases (about 10). The agent can't do everything at once.

**Question:** in what order should the agent work on them?

**Picture:** a waiting room. The sickest patient should be seen first.

---

## 2. The truth: how urgent each case really was

For past weeks, we know what really happened to each case. So we give each case a **true urgency label**:

| Label | Meaning |
|---|---|
| 3 | critical |
| 2 | urgent |
| 1 | low |
| 0 | none |

The model learns from these labels. It is never given a rule like "fewer days means more urgent". It has to find patterns like that by itself.

(In this project the data is synthetic. The labels come from a hidden simulator in `data_gen/generate.py`. The model never sees that simulator. It only sees the labels.)

---

## 3. Two "sorters"

We compare two ways of putting a list in order.

### Sorter 1: the baseline (a simple rule, no machine learning)

This is how a person might sort by hand:

1. Nearest date first.
2. If two dates are equal, the case with more missing documents first.

The code ([training/train.py](../training/train.py), `baseline_scores`):

```python
score = -days_to_nearest_hard_date + documents_missing_count / 10
```

**Real example:**

| Case | Days to date | Missing docs | Baseline score |
|---|---|---|---|
| CASE-3115 | 18 | 0 | −18 + 0 = **−18.0** |
| CASE-3118 | 17 | 1 | −17 + 0.1 = **−16.9** |

The higher score goes first, so the baseline puts **3118 before 3115**.

But 3115 was **critical** (label 3) and 3118 was **low** (label 1). The baseline got this pair wrong.

### Sorter 2: XGBoost (the machine learning model)

**Picture: a line of 144 judges.**

A case walks past 144 judges, one after another (each judge is one "tree").

1. Each judge asks a few yes/no questions about the case.
   Example: "Is the date less than 17 days away?" "Is it waiting for the employer?"
2. Each judge gives a **small number of points**: plus or minus.
3. The case's score = **all the points added together**.

**Real example, CASE-3115, its running total as it walks past the judges:**

| After judge | Score |
|---|---|
| 1 | −0.003 |
| 3 | −0.040 |
| 10 | −0.092 |
| 50 | −0.379 |
| 144 | **−0.482** |

CASE-3118 ends at **−0.85**. −0.48 is higher, so XGBoost puts **3115 first**. ✅ Correct.

**Why?** Some judges gave 3115 extra points because:
- it is waiting for the employer (+0.16 for 3115, −0.04 for 3118)
- nobody touched it for 24 days (+0.12 for 3115, 0.00 for 3118)

Those extra points were bigger than the "one day further away" difference.

(These pieces are called **SHAP values**. They split a score into one piece per feature. `shap_examples` in `training/train.py` calculates them.)

---

## 4. How the judges learned their points

This happened once, during training, on old weeks where we knew the truth.

**Picture: complaints in the waiting room.**

At the start, every case has score 0, so they are all tied. Then:

1. Look at every **pair** of cases in the same list.
2. If the more urgent case is not ahead of the other, the pair is **wrong**.
   The urgent case "complains": *push me up*. The other one gets *push down*.
3. A judge groups cases that answer its questions the same way, and gives the group the **average push**, but only a small part of it (5%).
4. Scores change a little. Complaints are counted again. The next judge fixes what is still wrong.

### Tiny example (3 cases, simplified pushes of +1 / −1)

| Case | True label | Score at start |
|---|---|---|
| A | 3 (critical) | 0 |
| B | 1 (low) | 0 |
| C | 0 (none) | 0 |

**Step 1: check every pair** (all tied, so all wrong):

- A vs B → A +1, B −1
- A vs C → A +1, C −1
- B vs C → B +1, C −1

**Step 2: add up each case's pushes:** A = **+2**, B = **0**, C = **−2**

**Step 3: the judge asks "Date less than 17 days?"**

- Yes: A → average push **+2**
- No: B and C → average push (0 − 2) ÷ 2 = **−1**

**Step 4: take only 5%** (the "learning rate", `eta = 0.05` in `XGBOOST_PARAMS`):

- Yes → 2 × 0.05 = **+0.10**
- No → −1 × 0.05 = **−0.05**

**New scores:** A = 0.10, B = −0.05, C = −0.05. A is now first. ✅
Only B vs C is still tied, so the next judge works on that.

**Why only 5%?** So that no single judge decides everything. Small steps let the next judges correct each other's mistakes.

**Why stop at 144 judges?** We allowed up to 1,000. After judge 144, adding more judges stopped helping on the validation weeks, so training stopped there ("early stopping").

(The real model uses weighted pushes, not +1 / −1, and pairs near the top of a list push harder. The steps are the same.)

---

## 5. The scores only make the line

The baseline's scores look like −18, −16.9. XGBoost's look like −0.48, −0.85. These are on very different scales. **That does not matter.**

**Picture:** two kids line up toys from biggest to smallest.
One kid measures in centimetres (30, 20, 10). The other in inches (12, 8, 4).
You don't compare their numbers. You only check: **is the line in the right order?**

Each sorter uses its own scores **only to make its line**. After that, the scores are thrown away.

---

## 6. Marking a line: NDCG

NDCG is the "teacher". It gives each line a mark from **0 to 1**.

- **1.0** = the line is in the perfect order.
- **Lower** = urgent cases are buried too low. Mistakes at the top cost the most.

**Picture: coins on a shelf.**

**Rule 1: each case is worth coins, by its true urgency.**

| Label | Coins |
|---|---|
| critical (3) | 7 |
| urgent (2) | 3 |
| low (1) | 1 |
| none (0) | 0 |

(Formula: coins = 2^label − 1. So 2³ − 1 = 7, 2² − 1 = 3, 2¹ − 1 = 1.)

**Rule 2: the lower a case sits, the fewer of its coins you keep.**

| Place | You keep |
|---|---|
| 1st | 100% |
| 2nd | 63% |
| 3rd | 50% |
| 4th | 43% |

**Mark = coins your line got ÷ coins the perfect line would get.**

### Real example: agent AGT-01, week of 12 Oct 2026 (4 cases)

**Perfect line:** critical, urgent, low, low
7×1.00 + 3×0.63 + 1×0.50 + 1×0.43 = 7 + 1.89 + 0.50 + 0.43 = **9.82 coins**

**Baseline line:** urgent, critical, low, low (closest date first, wrong)
3×1.00 + 7×0.63 + 1×0.50 + 1×0.43 = 3 + 4.41 + 0.50 + 0.43 = **8.34 coins**
Mark = 8.34 ÷ 9.82 = **0.85**

**XGBoost line:** critical, urgent, low, low (right)
**9.82 coins**. Mark = 9.82 ÷ 9.82 = **1.00**

### Where 63%, 50%, 43% come from

A fixed formula that NDCG always uses:

```
keep = 1 ÷ log2(place + 1)
```

`log2(x)` = how many times you double 1 to reach x. (log2(2) = 1, log2(4) = 2, log2(3) ≈ 1.58, log2(5) ≈ 2.32.)

| Place | Calculation | Keep |
|---|---|---|
| 1st | 1 ÷ log2(2) = 1 ÷ 1 | 100% |
| 2nd | 1 ÷ log2(3) = 1 ÷ 1.58 | 63% |
| 3rd | 1 ÷ log2(4) = 1 ÷ 2 | 50% |
| 4th | 1 ÷ log2(5) = 1 ÷ 2.32 | 43% |

We did not choose these numbers. They are the standard NDCG definition. In the code: `dcg` in [training/metrics.py](../training/metrics.py). It uses `log2(position + 2)` because Python counts places from 0, not 1.

We only mark the **top 10** places of each list ("NDCG@10"), because that is about one week of work for an agent.

---

## 7. The final numbers: 0.916 vs 0.948

1. Take the **80 test lists** (the newest 8 weeks × 10 agents). The model never saw these during training.
2. Each sorter makes a line for each list.
3. The teacher marks every line, like the 0.85 and 1.00 above.
4. Average the 80 marks for each sorter:

| Sorter | Average NDCG@10 |
|---|---|
| Baseline (simple rule) | **0.916** |
| XGBoost (model) | **0.948** |

Same lists, same teacher, same 0-to-1 scale. So we can compare them: **XGBoost puts urgent cases nearer the top.**

---

## 8. One-line summary of each idea

| Idea | In one line |
|---|---|
| Label | How urgent a case really was (0 to 3). |
| Baseline | Sort by nearest date, then missing documents. |
| XGBoost | 144 small judges add points; highest total goes first. |
| Push | "This case should be higher (or lower) than it is now." |
| eta (0.05) | Each judge only gives 5% of the push, so no judge decides alone. |
| Early stopping | Stop adding judges when they stop helping. |
| SHAP | Splits one case's score into one piece per feature: the "why". |
| NDCG | A 0-to-1 mark for how close a line is to the perfect order. |
