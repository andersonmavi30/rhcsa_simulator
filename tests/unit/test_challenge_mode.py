import pytest

from tasks.registry import TaskRegistry


pytestmark = pytest.mark.unit


@pytest.fixture(scope="module", autouse=True)
def initialized():
    TaskRegistry.initialize()


def test_challenge_bank_contains_original_tasks():
    tasks = TaskRegistry.get_challenge_tasks(count=10)

    assert len(tasks) == 2
    assert {task.id for task in tasks} == {
        "challenge_services_recovery_001",
        "challenge_permissions_shared_001",
    }


def test_challenge_tasks_have_exclusive_metadata():
    tasks = TaskRegistry.get_challenge_tasks(count=10)

    assert tasks
    assert all(task.challenge_only for task in tasks)
    assert all(task.exam_eligible is False for task in tasks)
    assert all(task.difficulty == "challenge" for task in tasks)
    assert all(task.task_source == "original_challenge" for task in tasks)


@pytest.mark.parametrize("mode", ["practice", "adaptive", "exam"])
def test_challenge_tasks_are_excluded_from_official_modes(mode):
    classes = TaskRegistry.get_tasks_by_mode(mode)

    assert all(
        getattr(task_class, "challenge_only", False) is False
        for task_class in classes
    )


def test_official_tasks_are_excluded_from_challenge():
    classes = TaskRegistry.get_tasks_by_mode("challenge")

    assert classes
    assert all(
        getattr(task_class, "challenge_only", False) is True
        for task_class in classes
    )


def test_challenge_session_uses_shared_lab_lifecycle(monkeypatch):
    from unittest.mock import MagicMock

    from core.challenge import ChallengeSession

    task = MagicMock(
        id="challenge_lifecycle_001",
        category="services",
        challenge_only=True,
    )

    calls = []
    panel = object()

    monkeypatch.setattr(
        "utils.helpers.select_task_count",
        lambda default=5: 1,
    )
    monkeypatch.setattr(
        TaskRegistry,
        "get_challenge_tasks",
        lambda count=None: [task],
    )
    monkeypatch.setattr(
        "core.task_env.prepare_session",
        lambda tasks: calls.append(("prepare_session", tasks)),
    )
    monkeypatch.setattr(
        "core.task_env.session_teardown",
        lambda tasks: calls.append(("session_teardown", tasks)),
    )
    monkeypatch.setattr(
        "core.task_gui.open_panel",
        lambda *args: panel,
    )
    monkeypatch.setattr(
        "core.task_gui.close_panel",
        lambda received: calls.append(("close_panel", received)),
    )

    session = ChallengeSession()
    monkeypatch.setattr(
        session,
        "_run_practice_task",
        lambda received, current, total: calls.append(
            ("run_task", received, current, total)
        ),
    )

    session.start()

    assert calls[0] == ("prepare_session", [task])
    assert calls[1] == ("run_task", task, 1, 1)
    assert calls[2] == ("session_teardown", [task])
    assert calls[3] == ("close_panel", panel)
