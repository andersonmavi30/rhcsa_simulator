"""Phase A / Step 3 unit tests: remote baseline, reboot, post-reboot, recovery."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.execution_target import lab_target
from core.post_reboot_validator import PostRebootValidator
from core.reboot_engine import RebootEngine
from core.recovery_cleanup import RecoveryCleanup
from core.session_context import SessionContext
from core.vm_reboot import VMRebootController
from tasks.base import SimpleTask


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_capture_task_baseline_routes_remotely_and_never_calls_local(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
    tmp_path: Path,
):
    mock_lab_run.side_effect = [
        (0, "active"),
        (0, "enabled"),
    ]
    task = SimpleTask("svc_persist_001", "services", "easy", 10)
    task.requires_persistence = True
    task.requires_reboot = True
    target = lab_target("10.10.30.17", name="vm2")
    task.set_execution_target(target, vm_id="vm2")

    ctx = SessionContext(mode="practice", vm_id="vm2")
    baseline = ctx.capture_task_baseline(
        task,
        commands=[
            ["systemctl", "is-active", "chronyd"],
            ["systemctl", "is-enabled", "chronyd"],
        ],
        expected={"chronyd": "active+enabled"},
    )

    assert baseline["vm_target"] == "vm2"
    assert baseline["validate_after_reboot"] is True
    assert baseline["original"]["systemctl is-active chronyd"]["stdout"] == "active"
    assert baseline["original"]["systemctl is-enabled chronyd"]["stdout"] == "enabled"
    assert mock_lab_run.call_count == 2
    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()

    # Checkpoint save + reload preserves baselines and vm_target
    ckpt = ctx.save_recovery_checkpoint(path=tmp_path)
    assert Path(ckpt).exists()
    restored = SessionContext.load_recovery_checkpoint(ctx.session_id, path=tmp_path)
    assert restored is not None
    assert restored.vm_target == "vm2"
    assert "svc_persist_001" in restored.baselines
    assert restored.baselines["svc_persist_001"]["vm_target"] == "vm2"


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_reboot_engine_boot_checks_use_remote_target(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    mock_lab_run.side_effect = [
        (0, ""),                    # findmnt --verify
        (0, "multi-user.target"),   # systemctl get-default
        (0, ""),                    # test -f /boot/grub2/grub.cfg
    ]
    target = lab_target("10.10.30.17", name="vm2")
    result = RebootEngine().simulate_reboot([], {}, target=target)

    assert result.boot_success is True
    assert mock_lab_run.call_count == 3
    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


def test_post_reboot_validator_classifies_connectivity_error_as_vm_unavailable():
    class DisconnectedTask(SimpleTask):
        def validate_persistence(self):
            raise TimeoutError("SSH connection timed out talking to 10.10.30.17")

    task = DisconnectedTask("net_001", "networking", "exam", 10)
    task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")
    runtime = SimpleNamespace(passed=True, score=10)

    result = PostRebootValidator().validate(task, runtime_result=runtime, vm_ready=True)

    assert result.status == "vm_unavailable"
    assert result.passed is False
    assert "no disponible" in result.message.lower()


def test_recovery_cleanup_preserves_checkpoint_on_teardown_failure(tmp_path: Path):
    ctx = SessionContext(mode="exam", vm_id="vm2")
    ckpt_path = Path(ctx.save_recovery_checkpoint(path=tmp_path))
    assert ckpt_path.exists()

    class FailingCleanupTask(SimpleTask):
        def teardown_environment(self):
            raise ConnectionError("VM2 unreachable")

    class TempCtx:
        def clear_recovery_checkpoint(self):
            ctx.clear_recovery_checkpoint(path=tmp_path)

    res = RecoveryCleanup().cleanup(
        FailingCleanupTask("t_fail", "services", "easy", 5),
        context=TempCtx(),
        post_reboot_validation_complete=True,
    )

    assert res.success is False
    assert ckpt_path.exists()
    assert any("preserved" in a for a in res.actions)


def test_vm_reboot_read_values_script_uses_single_newline_for_machine_id():
    captured = {}

    def fake_read_values(script, host=None, user=None, timeout=None):
        captured["script"] = script
        return (
            True,
            {
                "HOSTNAME": "vm2.example.com",
                "MACHINE_ID": "abc123",
                "SYSTEM_STATE": "running",
            },
            "",
        )

    controller = VMRebootController(
        connect_timeout=1,
        boot_timeout=1,
        retry_interval=0,
        max_retries=1,
    )
    with patch(
        "core.vm_reboot.lab_machine.load_config",
        return_value={"host": "10.10.30.17", "user": "root"},
    ), patch(
        "core.vm_reboot.lab_machine.read_values",
        side_effect=fake_read_values,
    ):
        res = controller.wait_for_vm_ready(
            {"host": "10.10.30.17", "user": "root"},
            expected_hostname="vm2.example.com",
        )

    assert res["success"] is True
    assert "\\n" not in captured["script"]
    assert res["states"].count("system_ready") == 1
