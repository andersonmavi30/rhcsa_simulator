"""
Coverage and lifecycle tests for the tasks added in 2G.4.
"""

from unittest.mock import patch

import pytest

from config.exam_objectives import get_objectives
from tasks.firewall import AddPortForwardTask
from tasks.networking import ConfigureStaticRouteTask
from tasks.registry import TaskRegistry


pytestmark = pytest.mark.unit


def test_new_tasks_cover_network_and_firewall_objectives():
    assert ConfigureStaticRouteTask().objective == "network_configuration"
    assert AddPortForwardTask().objective == "firewall_configuration"
    assert ConfigureStaticRouteTask().exam_domain == 5
    assert AddPortForwardTask().exam_domain == 7


def test_all_current_domains_have_registered_official_tasks():
    TaskRegistry.initialize()

    task_domains = set()
    for category in TaskRegistry.get_all_categories():
        for task_class in TaskRegistry.get_tasks_by_category(category):
            task = task_class()
            if getattr(task, "task_source", "") == "official_rhcsa":
                task_domains.add(getattr(task, "exam_domain", None))

    assert task_domains >= set(get_objectives())


def test_static_route_fault_lifecycle_is_reversible():
    task = ConfigureStaticRouteTask().generate()

    with patch("tasks.networking._ensure_practice_interface"),          patch("subprocess.run") as run:
        run.return_value.returncode = 0
        run.return_value.stderr = ""
        run.return_value.stdout = ""
        ok, _ = task.inject_fault()
        assert ok is True
        ok, _ = task.restore_fault()
        assert ok is True

    commands = [call.args[0] for call in run.call_args_list]
    assert any("nmcli" in command for command in commands)


def test_port_forward_fault_lifecycle_is_reversible():
    task = AddPortForwardTask().generate()

    with patch("subprocess.run") as run:
        run.return_value.returncode = 0
        run.return_value.stderr = ""
        run.return_value.stdout = ""
        ok, _ = task.inject_fault()
        assert ok is True
        ok, _ = task.restore_fault()
        assert ok is True

    commands = [call.args[0] for call in run.call_args_list]
    assert any("firewall-cmd" in command for command in commands)
