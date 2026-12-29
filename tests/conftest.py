"""
Shared fixtures for RHCSA Simulator v4.0.0 test suite.
"""

import sys
import os
import pytest

# Ensure project root is on sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def pytest_addoption(parser):
    parser.addoption("--configured-controller", action="store_true",
                     help="Run tests with synthetic pre-existing VM and disk registrations.")


@pytest.fixture(scope="session", autouse=True)
def _configured_controller(request, tmp_path_factory):
    if not request.config.getoption("--configured-controller"):
        yield
        return
    import json
    from core import lab_machine, nfs_server, task_flags
    from tasks import troubleshooting
    from utils import helpers
    state = tmp_path_factory.mktemp("configured-controller")
    sentinel = {
        "lab_machine.conf": {"host": "real-vm2.fixture.invalid", "user": "root"},
        "nfs_server.conf": {"host": "real-vm3.fixture.invalid", "exports": ["/exports/rhcsa/guests"]},
        "practice_devices.conf": {"mode": "real", "devices": ["/dev/disk/by-id/never-touch"]},
        "active_fault.json": {"faults": {"keep-existing": {"message": "preserve"}}},
        "flagged_tasks.json": {"acl_001": {"reason": "existing personal flag"}},
    }
    before = {}
    for name, content in sentinel.items():
        path = state / name
        path.write_text(json.dumps(content))
        before[path] = path.read_bytes()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(lab_machine, "STATE_DIR", str(state))
        patch.setattr(lab_machine, "CONFIG_PATH", str(state / "lab_machine.conf"))
        patch.setattr(nfs_server, "STATE_DIR", str(state))
        patch.setattr(nfs_server, "CONFIG_PATH", str(state / "nfs_server.conf"))
        patch.setattr(helpers, "PRACTICE_DEVICE_CONFIG", str(state / "practice_devices.conf"))
        patch.setattr(troubleshooting, "FAULT_STATE_FILE", str(state / "active_fault.json"))
        patch.setattr(task_flags, "FLAGS_PATH", str(state / "flagged_tasks.json"))
        yield
    assert all(path.read_bytes() == original for path, original in before.items())


@pytest.fixture(autouse=True)
def _isolate_simulator_state(tmp_path, monkeypatch):
    """Tests must not read a configured controller's credentials, disks or
    study history. Explicit remote scenarios install their own fake config.
    """
    from config import settings
    from core import lab_machine, nfs_server, boot_rescue, progress_code
    from core import exam_clock, task_flags, results_db, lab_cleanup
    from tasks import troubleshooting
    from utils import helpers

    state = tmp_path / "state"
    state.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    # A unit test with a mocked registration must never SSH into a real VM.
    # The subprocess-level lab tests deliberately prepend their own emulator.
    fake_bin = tmp_path / "no-live-ssh"
    fake_bin.mkdir()
    for name in ("ssh", "scp", "sftp", "ssh-copy-id"):
        command = fake_bin / name
        command.write_text("#!/bin/sh\nprintf 'Live SSH disabled during tests\n' >&2\nexit 255\n")
        command.chmod(0o700)
    monkeypatch.setenv("PATH", str(fake_bin) + os.pathsep + os.environ.get("PATH", ""))
    for module in (lab_machine, nfs_server):
        monkeypatch.setattr(module, "STATE_DIR", str(state))
    monkeypatch.setattr(lab_machine, "CONFIG_PATH", str(state / "lab_machine.conf"))
    monkeypatch.setattr(nfs_server, "CONFIG_PATH", str(state / "nfs_server.conf"))
    monkeypatch.setattr(boot_rescue, "STATE_PATH", str(state / "boot_rescue.json"))
    monkeypatch.setattr(troubleshooting, "FAULT_STATE_FILE", str(state / "active_fault.json"))
    monkeypatch.setattr(helpers, "PRACTICE_DEVICE_CONFIG", str(state / "practice_devices.conf"))
    monkeypatch.setattr(exam_clock, "STATE_FILE", str(state / "exam_clock"))
    monkeypatch.setattr(exam_clock, "QUERY_CMD", str(state / "exam-time-left"))
    monkeypatch.setattr(task_flags, "FLAGS_PATH", str(data / "flagged_tasks.json"))
    monkeypatch.setattr(settings, "DATA_DIR", data)
    monkeypatch.setattr(settings, "RESULTS_DIR", data / "results")
    monkeypatch.setattr(settings, "DB_PATH", data / "rhcsa_simulator.db")
    monkeypatch.setattr(results_db, "_results_db", None)
    monkeypatch.setattr(progress_code, "AUTOSAVE_PATH", tmp_path / "autosave-progress.code")
    # Session orchestration tests must not wipe the controller's actual disks,
    # delete its lab files or create loop devices. Tests for those helpers
    # explicitly install their own fake implementations and disk evidence.
    monkeypatch.setattr(helpers, "reset_practice_loops", lambda *a, **kw: [])
    monkeypatch.setattr(helpers, "create_practice_devices", lambda *a, **kw: [])
    monkeypatch.setattr(helpers, "get_spare_real_disks", lambda: [])
    monkeypatch.setattr(lab_cleanup, "clean", lambda *a, **kw: [])
    monkeypatch.setattr(helpers, "_device_alloc_pool", None)
    monkeypatch.setattr(helpers, "_device_alloc_idx", 0)


@pytest.fixture
def tmp_db(tmp_path):
    """Create a temporary ResultsDB backed by a temp SQLite file."""
    from core.results_db import ResultsDB
    db_path = tmp_path / "test_results.db"
    return ResultsDB(db_path=db_path)


@pytest.fixture
def sample_task():
    """Return a SimpleTask instance with known properties."""
    from tasks.base import SimpleTask
    from core.validator import ValidationResult, ValidationCheck

    def validation_func():
        return ValidationResult(
            task_id="test-task-001",
            passed=True,
            score=10,
            max_score=10,
            checks=[
                ValidationCheck(
                    name="test_check",
                    passed=True,
                    points=10,
                    message="Test passed",
                )
            ],
        )

    task = SimpleTask(
        id="test-task-001",
        category="users_groups",
        difficulty="exam",
        points=10,
        description="Create user testuser with UID 1500",
        validation_func=validation_func,
    )
    task.tags = ["user-management", "exam-critical"]
    task.exam_tips = ["Always verify with 'id' command"]
    task.requires_persistence = True
    return task


@pytest.fixture
def failing_task():
    """Return a SimpleTask that always fails validation."""
    from tasks.base import SimpleTask
    from core.validator import ValidationResult, ValidationCheck

    def validation_func():
        return ValidationResult(
            task_id="test-task-fail",
            passed=False,
            score=0,
            max_score=15,
            checks=[
                ValidationCheck(
                    name="fail_check",
                    passed=False,
                    points=0,
                    message="User not found",
                    max_points=15,
                )
            ],
        )

    task = SimpleTask(
        id="test-task-fail",
        category="lvm",
        difficulty="hard",
        points=15,
        description="Create LV data on vg_test",
        validation_func=validation_func,
    )
    return task


@pytest.fixture(scope="session")
def initialized_registry():
    """Initialize the TaskRegistry once per test session."""
    from tasks.registry import TaskRegistry
    TaskRegistry.initialize()
    return TaskRegistry
