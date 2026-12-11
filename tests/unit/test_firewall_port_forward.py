"""
Unit tests for fw_port_forward_001.
"""

from unittest.mock import patch

import pytest

from tasks.firewall import AddPortForwardTask
from validators.safe_executor import ExecutionResult


pytestmark = pytest.mark.unit


def _result(stdout="", success=True):
    return ExecutionResult(
        returncode=0 if success else 1,
        stdout=stdout,
        stderr="",
        success=success,
    )


def test_port_forward_metadata_and_initial_state():
    task = AddPortForwardTask().generate(
        config={"from_port": "8080", "proto": "tcp", "to_port": "80"},
        zone="public",
    )

    assert task.id == "fw_port_forward_001"
    assert task.category == "firewall"
    assert task.exam_domain == 7
    assert task.objective == "firewall_configuration"
    assert task.requires_persistence is True
    assert task.points == 8
    assert len(task.hints) >= 3


def test_port_forward_validation_passes_when_permanent_and_runtime_exist():
    task = AddPortForwardTask().generate(
        config={"from_port": "8080", "proto": "tcp", "to_port": "80"},
        zone="public",
    )

    output = "port=8080:proto=tcp:toport=80"

    with patch(
        "tasks.firewall.execute_safe",
        return_value=_result(output),
    ):
        result = task.validate()

    assert result.passed is True
    assert result.score == task.points


def test_port_forward_validation_fails_without_rule():
    task = AddPortForwardTask().generate(
        config={"from_port": "8080", "proto": "tcp", "to_port": "80"},
        zone="public",
    )

    with patch(
        "tasks.firewall.execute_safe",
        return_value=_result("", success=False),
    ):
        result = task.validate()

    assert result.passed is False
