"""Tests for fake_data/: the fake cases are valid, repeatable and can be stored in MongoDB."""

import bson
import pandas as pd
import pytest

from fake_data.make_fake_cases import MAIN_FIRST_MONDAY, generate_dataset, relevance_score
from fake_data.check_fake_cases import check_quality

SMALL_COUNT = 400


@pytest.fixture(scope="module")
def small_dataset():
    cases, outcomes = generate_dataset(SMALL_COUNT, MAIN_FIRST_MONDAY, 4, seed=1, id_prefix="TEST")
    return cases, outcomes


def test_small_dataset_passes_quality_checks(small_dataset):
    cases, outcomes = small_dataset
    problems = check_quality(pd.DataFrame(cases), pd.DataFrame(outcomes), SMALL_COUNT)
    assert problems == []


def test_quality_check_catches_a_broken_row(small_dataset):
    cases = pd.DataFrame(small_dataset[0])
    cases.loc[0, "days_to_nearest_hard_date"] = 12345
    problems = check_quality(cases, pd.DataFrame(small_dataset[1]), SMALL_COUNT)

    # One of the problems must name the broken field.
    found = False
    for problem in problems:
        if "days_to_nearest_hard_date" in problem:
            found = True
    assert found


def test_same_seed_gives_same_data():
    first = generate_dataset(20, MAIN_FIRST_MONDAY, 2, seed=5, id_prefix="T")
    second = generate_dataset(20, MAIN_FIRST_MONDAY, 2, seed=5, id_prefix="T")
    assert first == second


def test_documents_can_be_stored_in_mongodb(small_dataset):
    # bson.encode fails on numpy types, which MongoDB cannot store.
    cases, outcomes = small_dataset
    for document in cases + outcomes:
        bson.encode(document)


@pytest.mark.parametrize("missed, escalated, nearest, missing, law_changed, expected", [
    (True, False, 50, 0, False, 3),    # missed a date
    (False, False, 2, 0, False, 3),    # date in 2 days
    (False, False, 6, 0, False, 2),    # date in 6 days
    (False, False, 20, 1, True, 2),    # missing documents and law changed
    (False, False, 20, 1, False, 1),   # date in 20 days
    (False, False, 999, 0, False, 0),  # no hard date
])
def test_relevance_score_rules(missed, escalated, nearest, missing, law_changed, expected):
    assert relevance_score(missed, escalated, nearest, missing, law_changed) == expected
