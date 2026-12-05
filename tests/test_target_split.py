"""The charge-target filter's edges, on its own (the scenarios drive it whole)."""

from __future__ import annotations

from .conftest import load_module

target_split = load_module("target_split")


def _reading(value, stamp="2026-12-05T22:09:10Z"):
    return {"value": value, "timestamp": stamp}


def test_a_reading_without_a_value_or_timestamp_is_taken_as_it_comes():
    split = target_split.TargetSplit(split=True)

    assert split.take({"value": None, "timestamp": "t"}, rest=False)
    assert split.take({"value": 80, "timestamp": None}, rest=False)
    assert split.held is None


def test_a_marker_without_a_timestamp_is_ignored():
    split = target_split.TargetSplit()

    assert split.marker(None) is None
    assert not split.stamps


def test_a_marker_for_another_snapshot_frees_nothing():
    split = target_split.TargetSplit(split=True, full_value=80)

    assert not split.take(_reading(100, "a"), rest=False)
    assert split.marker("b") is None
    assert split.held is not None


def test_a_marker_seen_twice_is_remembered_once():
    split = target_split.TargetSplit()
    split.marker("a")
    split.marker("a")

    assert list(split.stamps) == ["a"]


def test_one_contradiction_is_not_enough():
    split = target_split.TargetSplit()
    split.take(_reading(80, "a"), rest=True)
    split.take(_reading(100, "b"), rest=False)
    split.take(_reading(80, "c"), rest=True)

    assert split.contradictions == 1
    assert not split.split


def test_an_applied_target_promoted_later_is_not_applied_twice():
    split = target_split.TargetSplit()

    assert split.take(_reading(80, "a"), rest=False)
    assert split.marker("a") is None
    assert split.full_value == 80
