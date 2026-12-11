"""
Registry balance and selection tests for 2G.7.
"""

from unittest.mock import patch

import pytest

from config import settings
from tasks.registry import TaskRegistry


pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def restore_exam_version():
    original = settings.get_exam_version()
    yield
    settings.set_exam_version(original)


def test_multi_task_selection_balances_categories_and_deduplicates():
    TaskRegistry.initialize()

    tasks = TaskRegistry.get_random_tasks(
        12,
        categories=["boot", "networking", "services"],
        mode="practice",
    )

    ids = [task.id for task in tasks]

    assert ids
    assert len(ids) == len(set(ids))
    assert {task.category for task in tasks} <= {
        "boot",
        "networking",
        "services",
    }


def test_difficulty_filter_is_respected_when_matching_tasks_exist():
    TaskRegistry.initialize()

    tasks = TaskRegistry.get_random_tasks(
        5,
        categories=["boot"],
        difficulty="easy",
        mode="practice",
    )

    assert tasks
    assert all(task.difficulty == "easy" for task in tasks)


def test_version_filter_excludes_v10_out_of_scope_containers():
    TaskRegistry.initialize()
    settings.set_exam_version(10)

    tasks = TaskRegistry.get_random_tasks(
        20,
        mode="practice",
    )

    assert all(task.category != "containers" for task in tasks)


def test_version_filter_includes_containers_in_v9():
    TaskRegistry.initialize()
    settings.set_exam_version(9)

    tasks = TaskRegistry.get_random_tasks(
        20,
        categories=["containers"],
        mode="practice",
    )

    assert tasks
    assert all(task.category == "containers" for task in tasks)


def test_small_bank_does_not_fail_or_repeat():
    TaskRegistry.initialize()

    tasks = TaskRegistry.get_random_tasks(
        50,
        categories=["flatpak"],
        mode="practice",
    )

    ids = [task.id for task in tasks]

    assert len(ids) <= TaskRegistry.get_task_count("flatpak")
    assert len(ids) == len(set(ids))


def test_exam_generation_balances_domains_without_duplicates():
    TaskRegistry.initialize()
    settings.set_exam_version(10)

    tasks = TaskRegistry.generate_exam(
        count=8,
        disk_budget=0,
        progressive=False,
    )

    ids = [task.id for task in tasks]
    domains = {task.exam_domain for task in tasks}

    assert len(ids) == len(set(ids))
    assert len(domains) >= 2


def test_progressive_generation_returns_empty_when_nothing_is_unlocked():
    TaskRegistry.initialize()

    with patch(
        "core.study_progress.get_study_progress"
    ) as progress:
        progress.return_value.get_studied_chapters.return_value = []

        with patch(
            "config.study_mapping.get_categories_for_chapters",
            return_value=[],
        ):
            tasks = TaskRegistry.generate_exam(
                count=8,
                disk_budget=0,
                progressive=True,
            )

    assert tasks == []


def test_official_modes_exclude_challenge_tasks():
    TaskRegistry.initialize()
    challenge = set(TaskRegistry.get_tasks_by_mode("challenge"))

    for mode in ("practice", "adaptive", "exam"):
        selected = set(TaskRegistry.get_tasks_by_mode(mode))
        assert selected.isdisjoint(challenge)
