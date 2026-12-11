"""
Unit tests for net_static_route_001.
"""

from unittest.mock import patch

import pytest

from tasks.networking import ConfigureStaticRouteTask
from validators.safe_executor import ExecutionResult


pytestmark = pytest.mark.unit


def _result(stdout="", success=True):
    return ExecutionResult(
        returncode=0 if success else 1,
        stdout=stdout,
        stderr="",
        success=success,
    )


def test_static_route_metadata_and_initial_state():
    task = ConfigureStaticRouteTask().generate(
        network="198.51.100.0",
        prefix=24,
        gateway="192.0.2.1",
    )

    assert task.id == "net_static_route_001"
    assert task.category == "networking"
    assert task.exam_domain == 5
    assert task.objective == "network_configuration"
    assert task.requires_persistence is True
    assert task.points == 8
    assert len(task.hints) >= 3


def test_static_route_validation_passes_when_persistent_and_runtime_route_exist():
    task = ConfigureStaticRouteTask().generate(
        network="198.51.100.0",
        prefix=24,
        gateway="192.0.2.1",
    )

    with patch(
        "tasks.networking.get_nmcli_connection_info",
        return_value={"ipv4.routes": "198.51.100.0/24 192.0.2.1"},
    ), patch(
        "tasks.networking.execute_safe",
        return_value=_result("198.51.100.0/24 via 192.0.2.1 dev dummy0"),
    ):
        result = task.validate()

    assert result.passed is True
    assert result.score == task.points


def test_static_route_validation_fails_without_route():
    task = ConfigureStaticRouteTask().generate(
        network="198.51.100.0",
        prefix=24,
        gateway="192.0.2.1",
    )

    with patch(
        "tasks.networking.get_nmcli_connection_info",
        return_value={"ipv4.routes": ""},
    ), patch(
        "tasks.networking.execute_safe",
        return_value=_result("", success=False),
    ):
        result = task.validate()

    assert result.passed is False
