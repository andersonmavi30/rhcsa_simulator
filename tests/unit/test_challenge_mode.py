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
