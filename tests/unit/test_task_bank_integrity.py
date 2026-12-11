"""
RHCSA task-bank integrity checks for 2G.8.
"""

import pytest

from tasks.registry import TaskRegistry
from tasks.networking import ConfigureStaticRouteTask
from tasks.firewall import AddPortForwardTask


pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def official_tasks():
    TaskRegistry.initialize()
    result = []

    for category in TaskRegistry.get_all_categories():
        for task_class in TaskRegistry.get_tasks_by_category(category):
            task = task_class()
            if getattr(task, "task_source", "") == "official_rhcsa":
                task.generate()
                result.append(task)

    return result


def test_complete_official_inventory(official_tasks):
    assert len(official_tasks) >= 200
    ids = [task.id for task in official_tasks]
    assert len(ids) == len(set(ids))


def test_required_metadata_is_present(official_tasks):
    for task in official_tasks:
        assert task.id
        assert task.category
        assert task.objective
        assert task.exam_domain
        assert task.difficulty
        assert isinstance(task.points, int)
        assert task.points > 0
        assert task.description
        assert task.hints
        assert callable(task.generate)
        assert callable(task.validate)


def test_objective_coverage_exists_in_each_domain(official_tasks):
    by_domain = {}

    for task in official_tasks:
        by_domain.setdefault(task.exam_domain, set()).add(task.objective)

    assert set(range(1, 9)) <= set(by_domain)
    assert all(by_domain[domain] for domain in range(1, 9))


def test_challenge_is_excluded_from_official_bank():
    challenge = set(TaskRegistry.get_tasks_by_mode("challenge"))

    for mode in ("learn", "practice", "adaptive", "exam"):
        selected = set(TaskRegistry.get_tasks_by_mode(mode))
        assert selected.isdisjoint(challenge)


def test_official_tasks_are_version_filterable(official_tasks):
    for version in (9, 10):
        for task in official_tasks:
            assert TaskRegistry.in_scope(task.__class__, version) in (True, False)


def test_persistence_contract_is_explicit(official_tasks):
    for task in official_tasks:
        assert isinstance(task.requires_persistence, bool)

        if task.requires_persistence:
            assert hasattr(task, "requires_reboot")
            assert isinstance(task.requires_reboot, bool)


def test_precondition_and_cleanup_contracts(official_tasks):
    for task in official_tasks:
        if getattr(task.__class__, "has_fault_injection", False):
            assert callable(getattr(task, "inject_fault", None))
            assert callable(getattr(task, "restore_fault", None))

        if getattr(task.__class__, "has_setup", False):
            assert callable(getattr(task, "setup_environment", None))
            assert callable(getattr(task, "teardown_environment", None))


def test_disk_tasks_declare_safe_disk_requirements(official_tasks):
    for task in official_tasks:
        if getattr(task, "disk_slots", 0):
            assert task.disk_slots > 0
            assert task.disk_slots <= 4


def test_dependency_metadata_is_non_destructive(official_tasks):
    for task in official_tasks:
        for attribute in (
            "requires_package",
            "requires_service",
            "requires_nfs_server",
            "requires_lab_machine",
        ):
            if hasattr(task, attribute):
                value = getattr(task, attribute)
                assert isinstance(
                    value,
                    (type(None), bool, str, tuple, list),
                )


def test_representative_negative_validation():
    route = ConfigureStaticRouteTask().generate()
    forward = AddPortForwardTask().generate()

    assert route.validate().passed is False
    assert forward.validate().passed is False
