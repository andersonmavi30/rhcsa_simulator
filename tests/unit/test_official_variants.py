"""
Official task variant contract tests.
"""

import pytest

from tasks.registry import TaskRegistry
from tasks.boot import SetDefaultTargetTask
from tasks.networking import ConfigureStaticRouteTask
from tasks.firewall import AddPortForwardTask
from tasks.users_groups import CreateUserWithUIDTask


pytestmark = pytest.mark.unit


VARIANT_TASKS = (
    SetDefaultTargetTask,
    ConfigureStaticRouteTask,
    AddPortForwardTask,
    CreateUserWithUIDTask,
)


def _generated(task_class, **params):
    task = task_class()
    task.generate(**params)
    return task


def test_official_variants_preserve_official_metadata():
    for task_class in VARIANT_TASKS:
        first = _generated(task_class)
        second = _generated(task_class)

        assert first.id == second.id
        assert first.category == second.category
        assert first.exam_domain == second.exam_domain
        assert first.objective == second.objective
        assert first.task_source == "official_rhcsa"
        assert second.task_source == "official_rhcsa"
        assert first.challenge_only is False
        assert second.challenge_only is False


def test_explicit_parameters_create_valid_official_variants():
    target_a = _generated(SetDefaultTargetTask, target="multi-user.target")
    target_b = _generated(SetDefaultTargetTask, target="graphical.target")
    assert target_a.target != target_b.target
    assert target_a.objective == target_b.objective

    route_a = _generated(
        ConfigureStaticRouteTask,
        network="198.51.100.0",
        gateway="192.0.2.1",
    )
    route_b = _generated(
        ConfigureStaticRouteTask,
        network="203.0.113.0",
        gateway="192.0.2.1",
    )
    assert route_a.network != route_b.network
    assert route_a.objective == route_b.objective

    forward_a = _generated(
        AddPortForwardTask,
        config={"from_port": "80", "proto": "tcp", "to_port": "8080"},
    )
    forward_b = _generated(
        AddPortForwardTask,
        config={"from_port": "443", "proto": "tcp", "to_port": "8443"},
    )
    assert forward_a.from_port != forward_b.from_port
    assert forward_a.to_port != forward_b.to_port
    assert forward_a.objective == forward_b.objective

    user_a = _generated(CreateUserWithUIDTask, username="variantusera", uid=3101)
    user_b = _generated(CreateUserWithUIDTask, username="variantuserb", uid=3102)
    assert user_a.username != user_b.username
    assert user_a.uid != user_b.uid
    assert user_a.objective == user_b.objective


def test_official_variants_are_available_in_official_modes_only():
    TaskRegistry.initialize()

    for mode in ("practice", "adaptive", "exam"):
        available = set(TaskRegistry.get_tasks_by_mode(mode))
        for task_class in VARIANT_TASKS:
            assert task_class in available

    challenge = set(TaskRegistry.get_tasks_by_mode("challenge"))
    for task_class in VARIANT_TASKS:
        assert task_class not in challenge


def test_challenge_bank_contains_only_challenge_tasks():
    TaskRegistry.initialize()

    for task_class in TaskRegistry.get_tasks_by_mode("challenge"):
        assert getattr(task_class, "challenge_only", False) is True
        assert getattr(task_class, "task_source", "") != "official_rhcsa"
