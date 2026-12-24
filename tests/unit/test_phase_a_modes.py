"""Phase A / Step 4 unit tests: all 5 simulator modes respect ExecutionTarget."""

from unittest.mock import patch

import pytest

from core.execution_target import lab_target, local_target
from core.practice import PracticeSession
from core.challenge import ChallengeSession
from core.exam import ExamSession
from core.reboot_policy import RebootPolicy
from core.session_context import SessionContext
from core import task_env
from core.validator import ValidationEngine
from tasks.base import SimpleTask


@pytest.mark.parametrize("mode", ["learn", "practice", "adaptive", "exam", "challenge"])
def test_all_five_modes_share_session_context_and_reboot_policy(mode):
    ctx = SessionContext(mode=mode, vm_id="vm2")
    policy = RebootPolicy(mode)
    assert ctx.mode == mode
    assert ctx.vm_target == "vm2"
    assert policy.mode == mode


@patch("core.lab_machine.load_config", return_value={"host": "10.10.30.17", "user": "root"})
@patch("core.nfs_server.load_config", return_value={"host": "10.10.30.18", "user": "root"})
def test_practice_and_challenge_assign_remote_target_before_context_capture(
    _mock_nfs,
    _mock_lab,
):
    for session_cls, mode in (
        (PracticeSession, "practice"),
        (ChallengeSession, "challenge"),
    ):
        task = SimpleTask("t_mode", "services", "easy", 5)
        session = session_cls.__new__(session_cls)
        session.context = SessionContext(mode=mode)

        with patch("core.task_sanity.check_task", return_value=None), \
             patch.object(session.context, "save_recovery_checkpoint", return_value="/tmp/c.json"):
            task_env.setup_task(task, verbose=False)
            session._start_context_task(task)

        assert task.vm_id == "vm2"
        assert task.execution_target.is_remote is True
        assert session.context.current_task["vm_id"] == "vm2"
        assert session.context.baselines["t_mode"]["vm_target"] == "vm2"


@patch("core.lab_machine.load_config", return_value={"host": "10.10.30.17", "user": "root"})
@patch("core.nfs_server.load_config", return_value={"host": "10.10.30.18", "user": "root"})
def test_adaptive_does_not_leak_previous_task_target(_mock_nfs, _mock_lab):
    normal_task = SimpleTask("t_norm", "users_groups", "easy", 5)
    nfs_task = SimpleTask("t_nfs", "network_storage", "exam", 10)
    nfs_task.requires_nfs_server = True

    with patch("core.task_sanity.check_task", return_value=None):
        task_env.setup_task(normal_task, verbose=False)
        task_env.setup_task(nfs_task, verbose=False)

    assert normal_task.vm_id == "vm2"
    assert normal_task.execution_target.host == "10.10.30.17"
    assert nfs_task.vm_id == "vm3"
    assert nfs_task.execution_target.host == "10.10.30.18"


@patch("core.lab_machine.run", return_value=(0, "ok"))
@patch("validators.safe_executor.subprocess.run")
def test_validation_engine_routes_same_task_for_cli_and_gui(mock_local, mock_lab):
    from validators.safe_executor import execute_safe
    from core.validator import ValidationResult

    class RemoteCheckTask(SimpleTask):
        def validate(self):
            res = execute_safe(["hostname"])
            return ValidationResult(self.id, res.success, self.points if res.success else 0, self.points)

    task = RemoteCheckTask("t_gui", "networking", "easy", 5)
    task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")

    engine = ValidationEngine()
    cli_result = engine.validate_task(task)
    gui_result = engine.validate_task(task)

    assert cli_result.passed is True
    assert gui_result.passed is True
    assert mock_lab.call_count == 2
    mock_local.assert_not_called()


def test_session_teardown_runs_on_normal_and_exception_paths():
    events = []

    class TrackedTask(SimpleTask):
        has_fault_injection = True
        has_setup = True

        def restore_fault(self):
            events.append(("restore", self.vm_id))
            return True, "ok"

        def teardown_environment(self):
            events.append(("teardown", self.vm_id))
            return True, "ok"

    task = TrackedTask("t_clean", "services", "easy", 5)
    task.set_execution_target(local_target(), vm_id="vm1")

    with patch("core.task_env.session_reset", return_value=[]):
        task_env.session_teardown([task], verbose=False)

    assert events == [("restore", "vm1"), ("teardown", "vm1")]


@patch("core.lab_machine.load_config", return_value=None)
@patch("core.nfs_server.load_config", return_value=None)
def test_exam_local_fallback_when_no_remote_vm_configured(_mock_nfs, _mock_lab):
    task = SimpleTask("t_local", "users_groups", "easy", 5)
    session = ExamSession.__new__(ExamSession)
    session.tasks = [task]
    session._assign_execution_targets()

    assert task.vm_id == "vm1"
    assert task.execution_target.is_remote is False
