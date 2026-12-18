from unittest.mock import patch

import pytest

from core.vm_reboot import VMRebootController


pytestmark = pytest.mark.unit


@pytest.fixture
def controller():
    return VMRebootController(
        connect_timeout=1,
        boot_timeout=1,
        retry_interval=0,
        max_retries=3,
    )


def registered_config():
    return {"host": "192.0.2.20", "user": "root"}


def test_ready_state_validates_ssh_systemd_and_hostname(controller):
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value=registered_config(),
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        return_value=True,
    ), patch(
        "core.vm_reboot.lab_machine.read_values",
        return_value=(
            True,
            {
                "HOSTNAME": "rhel-lab.example.com",
                "MACHINE_ID": "machine-001",
                "SYSTEM_STATE": "running",
            },
            "",
        ),
    ):
        result = controller.wait_for_vm_ready(
            {"host": "192.0.2.20", "user": "root"},
            expected_hostname="rhel-lab.example.com",
        )

    assert result["success"] is True
    assert result["state"] == "validation_complete"
    assert result["system_state"] == "running"
    assert result["hostname"] == "rhel-lab.example.com"
    assert result["fingerprint"]
    assert result["duration_seconds"] >= 0
    assert "waiting_for_ssh" in result["states"]
    assert "system_ready" in result["states"]
    assert "validation_started" in result["states"]
    assert "validation_complete" in result["states"]


def test_hostname_mismatch_fails_without_accepting_other_vm(controller):
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value=registered_config(),
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        return_value=True,
    ), patch(
        "core.vm_reboot.lab_machine.read_values",
        return_value=(
            True,
            {
                "HOSTNAME": "unexpected-host",
                "MACHINE_ID": "machine-001",
                "SYSTEM_STATE": "running",
            },
            "",
        ),
    ):
        result = controller.wait_for_vm_ready(
            {"host": "192.0.2.20", "user": "root"},
            expected_hostname="rhel-lab.example.com",
        )

    assert result["success"] is False
    assert result["state"] == "failed"
    assert result["error"] == "Hostname mismatch"
    assert "failed" in result["states"]


def test_fingerprint_mismatch_fails(controller):
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value=registered_config(),
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        return_value=True,
    ), patch(
        "core.vm_reboot.lab_machine.read_values",
        return_value=(
            True,
            {
                "HOSTNAME": "rhel-lab.example.com",
                "MACHINE_ID": "machine-001",
                "SYSTEM_STATE": "running",
            },
            "",
        ),
    ):
        result = controller.wait_for_vm_ready(
            {"host": "192.0.2.20", "user": "root"},
            expected_fingerprint="wrong-fingerprint",
        )

    assert result["success"] is False
    assert result["state"] == "failed"
    assert result["error"] == "VM fingerprint mismatch"


def test_degraded_system_is_accepted_as_ready(controller):
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value=registered_config(),
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        return_value=True,
    ), patch(
        "core.vm_reboot.lab_machine.read_values",
        return_value=(
            True,
            {
                "HOSTNAME": "rhel-lab.example.com",
                "MACHINE_ID": "machine-002",
                "SYSTEM_STATE": "degraded",
            },
            "",
        ),
    ):
        result = controller.wait_for_vm_ready(
            {"host": "192.0.2.20", "user": "root"},
        )

    assert result["success"] is True
    assert result["system_state"] == "degraded"


def test_timeout_returns_failed_state(controller):
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value=registered_config(),
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        return_value=False,
    ):
        result = controller.wait_for_vm_ready(
            {"host": "192.0.2.20", "user": "root"},
        )

    assert result["success"] is False
    assert result["state"] == "failed"
    assert "timeout" in result["error"].lower()
    assert result["duration_seconds"] >= 0
