"""
Regression tests for Adaptive and Exam SessionContext integration.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core.adaptive import AdaptiveMode
from core.exam import ExamSession
from core.validator import ValidationResult
from tasks.registry import TaskRegistry


pytestmark = pytest.mark.unit


def _task(task_id, category="lvm"):
    return SimpleNamespace(
        id=task_id,
        category=category,
        chapter=None,
        objective=None,
        task_source="official_rhcsa",
        points=10,
        score=10,
        max_score=10,
    )


def test_adaptive_context_uses_adaptive_mode(monkeypatch):
    db = MagicMock()
    db.get_category_stats.return_value = {
        "attempts": 0,
        "success_rate": 0.0,
    }

    monkeypatch.setattr(
        "core.adaptive.get_results_db",
        lambda: db,
    )

    mode = AdaptiveMode()

    assert mode.context.mode == "adaptive"
    assert mode.context.variant is None


def test_adaptive_generation_requests_adaptive_task_mode(monkeypatch):
    db = MagicMock()
    db.get_category_stats.return_value = {
        "attempts": 0,
        "success_rate": 0.0,
    }

    monkeypatch.setattr(
        "core.adaptive.get_results_db",
        lambda: db,
    )

    calls = []
    generated_task = _task("official-lvm-001")

    def fake_get_random_task(**kwargs):
        calls.append(kwargs)
        return generated_task

    monkeypatch.setattr(
        TaskRegistry,
        "get_all_categories",
        lambda: ["lvm"],
    )
    monkeypatch.setattr(
        TaskRegistry,
        "get_random_task",
        fake_get_random_task,
    )

    mode = AdaptiveMode()
    mode.tasks_per_session = 1

    tasks = mode._generate_tasks(["lvm"])

    assert tasks == [generated_task]
    assert calls
    assert all(call["mode"] == "adaptive" for call in calls)


def test_exam_context_tracks_tasks_and_persistence():
    session = ExamSession(
        task_count=2,
        timer_enabled=False,
        reboot_simulation=True,
    )

    task_one = _task("exam-task-001", "users_groups")
    task_two = _task("exam-task-002", "lvm")

    result_one = ValidationResult(
        task_id=task_one.id,
        passed=True,
        score=10,
        max_score=10,
        checks=[],
    )
    result_two = ValidationResult(
        task_id=task_two.id,
        passed=True,
        score=10,
        max_score=10,
        checks=[],
    )

    session.tasks = [task_one, task_two]

    for task, result in (
        (task_one, result_one),
        (task_two, result_two),
    ):
        session._start_context_task(task)
        session.context.record_attempt(
            passed=result.passed,
            score=result.score,
            max_score=result.max_score,
        )
        session.context.finish_task(
            passed=result.passed,
            score=result.score,
            max_score=result.max_score,
        )

    reboot_result = SimpleNamespace(
        boot_success=True,
        tasks_lost_points=[task_two.id],
        persistence_results={
            task_one.id: SimpleNamespace(passed=True),
            task_two.id: SimpleNamespace(passed=False),
        },
    )

    session._finish_context_tasks(
        [result_one, result_two],
        reboot_result,
    )

    assert session.context.mode == "exam"
    assert session.context.session_id == session.exam_id
    assert len(session.context.task_history) == 2

    first = session.context.task_history[0]
    second = session.context.task_history[1]

    assert first["result"]["passed"] is True
    assert first["result"]["persistence_passed"] is True

    assert second["result"]["passed"] is False
    assert second["result"]["score"] == 0
    assert second["result"]["persistence_passed"] is False
