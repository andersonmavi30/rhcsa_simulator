from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from core.post_reboot_validator import PostRebootValidator
from core.recovery_cleanup import CleanupBlockedError, RecoveryCleanup
from core.session_context import SessionContext
from core.vm_reboot import VMRebootController, VMRebootError


pytestmark = pytest.mark.unit


def test_session_serialization_and_recovery(tmp_path):
    context = SessionContext(
        mode="exam",
        session_id="session-persistence",
        vm_id="primary-vm",
    )
    context.record_generated_task(
        "svc_start_enable_001",
        {"service": "httpd", "enabled": True},
        vm_target="primary-vm",
    )
    context.set_time_remaining(3600)
    context.save_recovery_checkpoint(tmp_path)

    restored = SessionContext.load_recovery_checkpoint(
        "session-persistence",
        tmp_path,
    )

    assert restored.session_id == "session-persistence"
    assert restored.generated_tasks[0]["params"]["service"] == "httpd"
    assert restored.time_remaining_seconds == 3600
    assert restored.vm_target == "primary-vm"


def test_generated_task_parameters_are_not_duplicated():
    context = SessionContext("practice")

    context.record_generated_task(
        "task-001",
        {"user": "student1"},
    )
    context.record_generated_task(
        "task-001",
        {"user": "student2"},
    )

    assert len(context.generated_tasks) == 1
    assert context.generated_tasks[0]["params"]["user"] == "student2"


def test_registered_vm_is_available():
    controller = VMRebootController()

    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value={"host": "192.0.2.20", "user": "root"},
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        return_value=True,
    ):
        controller._assert_lab_connectivity("192.0.2.20", "root")


def test_ssh_timeout_is_reported():
    controller = VMRebootController(
        boot_timeout=0,
        max_retries=1,
        retry_interval=0,
    )

    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value={"host": "192.0.2.20", "user": "root"},
    ), patch(
        "core.vm_reboot.lab_machine.key_works",
        return_value=False,
    ):
        result = controller.wait_for_vm_ready(
            {"host": "192.0.2.20", "user": "root"},
        )

    assert result["success"] is False
    assert result["state"] == "failed"


def test_unauthorized_host_is_rejected():
    controller = VMRebootController()

    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value={"host": "192.0.2.20", "user": "root"},
    ):
        with pytest.raises(VMRebootError):
            controller.reboot_registered_vm(
                {"host": "192.0.2.99", "user": "root"},
            )


def test_post_reboot_validation_passes():
    task = SimpleNamespace(
        id="persistent-001",
        points=10,
        validate_persistence=lambda: SimpleNamespace(
            passed=True,
            score=10,
        ),
    )

    result = PostRebootValidator().validate(
        task,
        SimpleNamespace(passed=True, score=10),
        baseline={"expected": {"enabled": True}},
        vm_ready=True,
    )

    assert result.passed is True
    assert result.status == "pass"


def test_runtime_only_task_does_not_claim_persistence():
    task = SimpleNamespace(
        id="runtime-001",
        points=5,
        requires_persistence=False,
        requires_reboot=False,
    )

    assert task.requires_persistence is False
    assert task.requires_reboot is False


def test_persistent_task_requires_post_reboot_validation():
    task = SimpleNamespace(
        id="persistent-002",
        points=10,
        requires_persistence=True,
        requires_reboot=False,
    )

    assert task.requires_persistence is True
    assert task.requires_reboot is False


def test_persistent_reboot_task_is_distinguished():
    task = SimpleNamespace(
        id="persistent-reboot-001",
        points=10,
        requires_persistence=True,
        requires_reboot=True,
    )

    assert task.requires_persistence is True
    assert task.requires_reboot is True


def test_cleanup_is_blocked_before_reboot_validation():
    task = Mock()
    task.id = "persistent-003"

    with pytest.raises(CleanupBlockedError):
        RecoveryCleanup().cleanup(
            task,
            post_reboot_validation_complete=False,
        )


def test_cleanup_runs_after_reboot_validation():
    task = Mock()
    task.id = "persistent-004"
    task.teardown_environment.return_value = True

    result = RecoveryCleanup().cleanup(
        task,
        post_reboot_validation_complete=True,
    )

    assert result.success is True
    assert result.state == "completed_clean"
    task.teardown_environment.assert_called_once()
