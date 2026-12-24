"""Step 4 comprehensive audit tests for Learn, Practice, Adaptive, Exam, Challenge, CLI, GUI, and SessionContext."""

import sys
from unittest.mock import patch

import pytest

from core.execution_target import (
    get_active_target,
    lab_target,
    local_target,
    use_execution_target,
)
from core.exam import ExamSession, run_exam_mode
from core.learn import LearnMode
from core.practice import PracticeSession
from core.reboot_policy import RebootPolicy
from core.session_context import SessionContext
from core import task_gui
from tasks.base import SimpleTask


def test_active_target_cleared_after_exception():
    remote = lab_target("10.10.30.17", name="vm2")
    assert get_active_target() is None
    with pytest.raises(RuntimeError, match="boom"):
        with use_execution_target(remote):
            assert get_active_target() is remote
            raise RuntimeError("boom")
    assert get_active_target() is None


def test_learn_launch_practice_runs_session_teardown_on_ctrl_c():
    task = SimpleTask("t_learn", "services", "easy", 5)
    learn = LearnMode()
    learn.gui_port = None
    learn.gui_bind = "127.0.0.1"

    with patch("tasks.registry.TaskRegistry.initialize"), \
         patch("tasks.registry.TaskRegistry.get_practice_tasks", return_value=[task]), \
         patch("core.task_gui.open_panel", return_value=None), \
         patch("core.task_gui.close_panel"), \
         patch.object(PracticeSession, "_run_practice_task", side_effect=KeyboardInterrupt), \
         patch("core.task_env.session_teardown") as mock_teardown:
        with pytest.raises(KeyboardInterrupt):
            learn._launch_practice("services")

    mock_teardown.assert_called_once_with([task], verbose=False)


def test_task_gui_build_state_shows_remote_vm2_and_vm3_hosts_and_vm_id():
    vm1_task = SimpleTask("t1", "users_groups", "easy", 5)
    vm1_task.set_execution_target(local_target(), vm_id="vm1")

    vm2_task = SimpleTask("t2", "services", "easy", 5)
    vm2_task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")

    vm3_task = SimpleTask("t3", "network_storage", "exam", 10)
    vm3_task.requires_nfs_server = True
    vm3_task.set_execution_target(lab_target("10.10.30.18", name="vm3"), vm_id="vm3")

    state = task_gui.build_state([vm1_task, vm2_task, vm3_task], remaining_seconds=120)
    by_id = {item["id"]: item for item in state["tasks"]}

    assert by_id["t1"]["vm_id"] == "vm1"
    assert by_id["t2"]["vm_id"] == "vm2"
    assert by_id["t2"]["host"] == "10.10.30.17"
    assert by_id["t3"]["vm_id"] == "vm3"
    assert by_id["t3"]["host"] == "10.10.30.18"


def test_exam_start_context_task_records_vm_id_and_contract():
    task = SimpleTask("t_exam", "firewall", "exam", 10)
    task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")

    session = ExamSession.__new__(ExamSession)
    session.context = SessionContext(mode="exam")
    with patch.object(session.context, "save_recovery_checkpoint", return_value="/tmp/e.json"):
        session._start_context_task(task)

    assert session.context.current_task["vm_id"] == "vm2"
    assert session.context.generated_tasks[0]["vm_target"] == "vm2"
    assert session.context.baselines["t_exam"]["vm_target"] == "vm2"


def test_run_exam_mode_stops_clock_on_keyboard_interrupt():
    task = SimpleTask("t_exam", "services", "easy", 5)
    session = ExamSession.__new__(ExamSession)
    session.tasks = [task]
    session.start = lambda: None
    session._close_context = lambda: None
    session._stop_task_panel = lambda: None

    with patch("core.exam._select_exam_task_count", return_value=1), \
         patch("core.exam._select_reboot_simulation", return_value=False), \
         patch("core.exam.ExamSession", return_value=session), \
         patch("core.exam._wait_for_submit", side_effect=KeyboardInterrupt), \
         patch("core.exam_clock.stop") as mock_stop:
        with pytest.raises(KeyboardInterrupt):
            run_exam_mode()

    mock_stop.assert_called_once()


def test_challenge_mode_is_isolated_from_exam_and_real_reboot():
    policy = RebootPolicy("challenge")
    assert policy.challenge_isolated() is True
    assert policy.allows_real_reboot(authorized_lab_vm=True) is False
    assert policy.should_validate_persistence() is False


@pytest.mark.parametrize(
    "argv",
    [
        ["rhcsa_simulator.py", "--learn"],
        ["rhcsa_simulator.py", "--practice", "services"],
        ["rhcsa_simulator.py", "--adaptive"],
        ["rhcsa_simulator.py", "--exam"],
        ["rhcsa_simulator.py", "--challenge"],
        ["rhcsa_simulator.py", "--quick"],
    ],
)
def test_cli_flags_parse_cleanly(argv):
    import rhcsa_simulator

    with patch.object(sys, "argv", argv):
        args = rhcsa_simulator.parse_args()

    assert args is not None
    selected = sum(
        bool(v)
        for v in (
            args.learn,
            args.practice,
            args.adaptive,
            args.exam,
            args.challenge,
            args.quick,
        )
    )
    assert selected == 1


def test_session_context_roundtrip_preserves_vm_target_and_metadata():
    ctx = SessionContext(mode="exam", vm_id="vm2")
    ctx.start_task(
        task_id="t_rt",
        category="networking",
        chapter=12,
        objective="Configure networking",
        task_source="official_rhcsa",
        vm_id="vm2",
    )
    ctx.record_generated_task("t_rt", {"iface": "dummy0"}, vm_target="vm2")
    ctx.record_attempt(passed=True, score=10, max_score=10)
    ctx.capture_baseline("t_rt", expected={"ip": "192.0.2.10"}, vm_target="vm2")
    ctx.set_time_remaining(3600)
    ctx.finish_task(passed=True, score=10, max_score=10, persistence_passed=True)

    restored = SessionContext.from_dict(ctx.to_dict())
    assert restored.mode == "exam"
    assert restored.vm_id == "vm2"
    assert restored.vm_target == "vm2"
    assert restored.time_remaining_seconds == 3600
    assert restored.baselines["t_rt"]["vm_target"] == "vm2"
    assert restored.task_history[0]["vm_id"] == "vm2"
    assert restored.task_history[0]["attempts"] == 1
