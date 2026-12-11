"""
Strict Challenge-mode isolation tests.
"""

import pytest

from tasks.registry import TaskRegistry


pytestmark = pytest.mark.unit


def _classes(mode):
    TaskRegistry.initialize()
    return TaskRegistry.get_tasks_by_mode(mode)


def test_challenge_contains_only_explicit_challenge_tasks():
    classes = _classes("challenge")

    assert classes
    assert all(
        getattr(task_class, "challenge_only", False) is True
        for task_class in classes
    )


def test_official_modes_exclude_all_challenge_tasks():
    challenge = set(_classes("challenge"))

    for mode in ("learn", "practice", "adaptive", "exam"):
        selected = set(_classes(mode))
        assert selected.isdisjoint(challenge)

        assert all(
            getattr(task_class, "challenge_only", False) is False
            for task_class in selected
        )


def test_official_tasks_never_enter_challenge_by_name_or_category():
    challenge = set(_classes("challenge"))

    for category in TaskRegistry.get_all_categories():
        for task_class in TaskRegistry.get_tasks_by_category(category):
            task = task_class()

            if getattr(task, "task_source", "") == "official_rhcsa":
                assert task_class not in challenge
                assert getattr(task_class, "challenge_only", False) is False


def test_shared_categories_do_not_contaminate_official_modes():
    challenge = set(_classes("challenge"))

    challenge_categories = {
        task_class().category
        for task_class in challenge
    }

    assert challenge_categories

    for mode in ("practice", "adaptive", "exam"):
        selected = set(_classes(mode))

        for task_class in selected:
            task = task_class()

            if task.category in challenge_categories:
                assert task_class not in challenge
                assert getattr(task_class, "challenge_only", False) is False


def test_challenge_tasks_have_non_official_source():
    for task_class in _classes("challenge"):
        task = task_class()
        assert getattr(task, "task_source", "") != "official_rhcsa"
