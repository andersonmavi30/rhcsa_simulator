from unittest.mock import patch

import pytest

from core.vm_reboot import VMRebootController, VMRebootError


pytestmark = pytest.mark.unit


@pytest.fixture
def controller():
    return VMRebootController(
        connect_timeout=1,
        boot_timeout=1,
        retry_interval=0,
        max_retries=2,
    )


def test_rejects_missing_target(controller):
    with pytest.raises(VMRebootError, match="No laboratory VM target"):
        controller.reboot_registered_vm(None)


def test_rejects_unregistered_target(controller):
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value={"host": "192.0.2.20", "user": "root"},
    ):
        with pytest.raises(VMRebootError, match="not the registered"):
            controller.reboot_registered_vm(
                {"host": "192.0.2.21", "user": "root"}
            )


def test_rejects_localhost(controller):
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value={"host": "localhost", "user": "root"},
    ):
        with pytest.raises(VMRebootError, match="simulator host"):
            controller.reboot_registered_vm(
                {"host": "localhost", "user": "root"}
            )


def test_rejects_unreachable_registered_vm(controller):
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value={"host": "192.0.2.20", "user": "root"},
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        return_value=False,
    ):
        with pytest.raises(VMRebootError, match="not reachable"):
            controller.reboot_registered_vm(
                {"host": "192.0.2.20", "user": "root"}
            )


def test_reboot_saves_checkpoint_and_waits_for_ssh(controller):
    key_results = iter([True, False, True])

    context = type(
        "Context",
        (),
        {
            "save_recovery_checkpoint": lambda self: (
                "/tmp/session-recovery.json"
            )
        },
    )()

    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value={"host": "192.0.2.20", "user": "root"},
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        side_effect=lambda **kwargs: next(key_results),
    ), patch(
        "core.vm_reboot.lab_machine.run",
        return_value=(0, "reboot requested"),
    ):
        result = controller.reboot_registered_vm(
            {"host": "192.0.2.20", "user": "root"},
            context=context,
        )

    assert result["success"] is True
    assert result["host"] == "192.0.2.20"
    assert result["checkpoint"] == "/tmp/session-recovery.json"
    assert result["attempts"] == 2


def test_reboot_failure_after_timeout(controller):
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value={"host": "192.0.2.20", "user": "root"},
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        side_effect=[True, False, False],
    ), patch(
        "core.vm_reboot.lab_machine.run",
        return_value=(0, "reboot requested"),
    ):
        with pytest.raises(VMRebootError, match="did not return"):
            controller.reboot_registered_vm(
                {"host": "192.0.2.20", "user": "root"}
            )
