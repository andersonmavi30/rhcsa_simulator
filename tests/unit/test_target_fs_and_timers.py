"""Exercise actual files in isolated VM2/VM3 fixtures, not the controller."""
import json
from pathlib import Path
import shlex
import subprocess

import pytest

from core import target_fs
from core.execution_target import lab_target, use_execution_target
from core.validator import ValidationEngine
from core.lab_machine import RemoteOutput
from tasks import systemd_timers as timers
from tasks import troubleshooting as faults
from validators.file_validators import validate_file_exists, validate_file_permissions


@pytest.fixture
def remote_files(tmp_path, monkeypatch):
    roots = {host: tmp_path / host for host in ("vm2", "vm3")}
    for root in roots.values():
        root.mkdir()
    history = []
    statuses = {}
    def real_path(host, name):
        return roots[host] / name.lstrip("/")
    def run(script, host=None, user=None, timeout=120):
        history.append((host, script))
        command = shlex.split(script)
        if command[:2] == ["python3", "-c"]:
            op, args, kwargs = json.loads(command[3])
            if op in {"copy", "copy2", "move"}:
                args = [str(real_path(host, value)) for value in args]
            elif args and isinstance(args[0], str) and args[0].startswith("/"):
                args[0] = str(real_path(host, args[0]))
            command[3] = json.dumps([op, args, kwargs])
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
            return result.returncode, RemoteOutput(result.stdout, result.stderr)
        if command[0] == "cat":
            p = real_path(host, command[-1])
            return (0, p.read_text()) if p.is_file() else (1, "")
        if command[:2] == ["systemctl", "is-active"]:
            active = statuses.get((host, command[2]), (False, False))[0]
            return (0, "active") if active else (3, "inactive")
        if command[:2] == ["systemctl", "is-enabled"]:
            enabled = statuses.get((host, command[2]), (False, False))[1]
            return (0, "enabled") if enabled else (1, "disabled")
        if command[:2] in (["systemctl", "stop"], ["systemctl", "disable"]):
            statuses[(host, command[2])] = (False, False)
            return 0, ""
        if command == ["systemctl", "daemon-reload"] or command == ["true"]:
            return 0, ""
        return 1, ""
    monkeypatch.setattr("core.lab_machine.run", run)
    monkeypatch.setattr("core.lab_machine.load_config", lambda: {"host": "vm2", "user": "root"})
    monkeypatch.setattr("core.nfs_server.load_config", lambda: {"host": "vm3", "user": "root"})
    monkeypatch.setattr(faults, "FAULT_STATE_FILE", str(tmp_path / "faults.json"))
    for host in roots:
        real_path(host, "/etc/systemd/system").mkdir(parents=True)
        real_path(host, "/tmp").mkdir()
    return real_path, history, statuses


def test_target_fs_read_write_stat_and_controller_isolation(remote_files, tmp_path):
    path, history, _ = remote_files
    for machine, content in (("vm2", "practice file\n"), ("vm3", "rescue file\n")):
        file = path(machine, "/tmp/sample")
        file.write_text(content)
        file.chmod(0o4755 if machine == "vm2" else 0o600)
    local = tmp_path / "local"
    local.write_text("controller")
    target = lab_target("vm2")
    with use_execution_target(target):
        assert target_fs.read_text("/tmp/sample") == "practice file\n"
        assert validate_file_exists("/tmp/sample", "file")
        assert validate_file_permissions("/tmp/sample", "4755")
        assert not validate_file_permissions("/tmp/sample", "755")
        assert not target_fs.exists(str(local))
        with target_fs.open_text("/tmp/sample", "a") as file:
            file.write("exact second line\n")
    assert path("vm2", "/tmp/sample").read_text() == "practice file\nexact second line\n"
    assert path("vm3", "/tmp/sample").read_text() == "rescue file\n"
    assert local.read_text() == "controller"
    assert all(host == "vm2" for host, _ in history)


TIMER_CLASSES = [timers.CreateSystemdTimerTask, timers.CreateOnCalendarTimerTask,
                 timers.CreateOnBootTimerTask, timers.CreateMonotonicTimerTask,
                 timers.ConvertCronToTimerTask, timers.TroubleshootTimerTask,
                 timers.EnableTimerTask, timers.ListActiveTimersTask]


@pytest.mark.parametrize("task_class", TIMER_CLASSES, ids=lambda c: c.__name__)
def test_each_timer_validator_positive_and_wrong_state(task_class, remote_files):
    path, history, statuses = remote_files
    task = task_class().generate()
    task.set_execution_target(lab_target("vm2"), "vm2")
    engine = ValidationEngine()
    assert not engine.validate_task(task).passed
    if isinstance(task, timers.ListActiveTimersTask):
        target = path("vm2", task.output_file)
        target.write_text("NEXT LEFT LAST PASSED UNIT ACTIVATES\nfstrim.timer fstrim.service\n")
        assert engine.validate_task(task).passed
        target.write_text("not timer data")
        assert not engine.validate_task(task).passed
        return
    service = path("vm2", f"/etc/systemd/system/{task.timer_name}.service")
    timer = path("vm2", f"/etc/systemd/system/{task.timer_name}.timer")
    if task_class is timers.CreateOnBootTimerTask:
        schedule = f"OnBootSec={task.onboot_delay}"
    elif task_class is timers.CreateMonotonicTimerTask:
        schedule = f"OnBootSec={task.interval}\nOnUnitActiveSec={task.interval}"
    elif task_class is timers.ConvertCronToTimerTask:
        schedule = f"OnCalendar={task.oncalendar_equivalent}"
    else:
        schedule = f"OnCalendar={getattr(task, 'on_calendar', '*-*-* 06:00:00')}"
    expected_command = getattr(task, "command", "/usr/bin/true")
    service.write_text(f"[Service]\nExecStart={expected_command}\n")
    timer.write_text(f"[Timer]\n{schedule}\n[Install]\nWantedBy=timers.target\n")
    statuses[("vm2", task.timer_name + ".timer")] = (True, True)
    result = engine.validate_task(task)
    assert result.passed and result.score == task.points, result.to_dict()
    if task_class is timers.EnableTimerTask:
        statuses[("vm2", task.timer_name + ".timer")] = (True, False)
    else:
        # A comment containing the requested value is not a valid unit.
        timer.write_text(f"[Timer]\n# {schedule.replace(chr(10), chr(10)+'# ')}\nOnCalendar=wrong\n")
    assert not engine.validate_task(task).passed
    assert all(host == "vm2" for host, _ in history)


def test_timer_setup_and_stale_recovery_run_on_original_host(remote_files):
    path, history, statuses = remote_files
    task = timers.EnableTimerTask().generate()
    task.set_execution_target(lab_target("vm2"), "vm2")
    with use_execution_target(task.execution_target):
        assert task.setup_environment()[0]
    unit = task.timer_name + ".timer"
    assert path("vm2", "/etc/systemd/system/" + unit).exists()
    assert not path("vm3", "/etc/systemd/system/" + unit).exists()
    assert faults.get_active_faults()[task.id]["_target"]["host"] == "vm2"
    assert faults.restore_any_active_fault()[0]
    assert not path("vm2", "/etc/systemd/system/" + unit).exists()
    assert not faults.get_active_faults()
    assert all(host == "vm2" for host, _ in history)


def test_remote_nonzero_stdout_not_lost(remote_files):
    target = lab_target("vm2")
    result = target.safe_command(["systemctl", "is-active", "missing"])
    assert result.returncode == 3 and result.stdout == "inactive"


def test_archive_setup_extract_wrong_content_and_cleanup(remote_files, monkeypatch):
    from tasks.essential_tools import ExtractArchiveTask
    from core import lab_machine
    _, _, _ = remote_files
    path, history, _ = remote_files
    original = lab_machine.run
    def run(script, host=None, user=None, timeout=120):
        parts = shlex.split(script)
        if parts[0] == "tar":
            history.append((host, script))
            cmd = [str(path(host, part)) if part.startswith("/") else part for part in parts]
            result = subprocess.run(cmd, capture_output=True, text=True)
            return result.returncode, RemoteOutput(result.stdout, result.stderr)
        return original(script, host=host, user=user, timeout=timeout)
    monkeypatch.setattr(lab_machine, "run", run)
    task = ExtractArchiveTask().generate()
    task.set_execution_target(lab_target("vm2"), "vm2")
    with use_execution_target(task.execution_target):
        assert task.setup_environment()[0]
    candidate_dir = path("vm2", task.extract_path)
    candidate_dir.mkdir()
    (candidate_dir / "README").write_text("wrong")
    assert not ValidationEngine().validate_task(task).passed
    subprocess.run(["tar", "-xf", str(path("vm2", task.archive_path)), "-C", str(candidate_dir)], check=True)
    assert ValidationEngine().validate_task(task).passed
    assert faults.restore_any_active_fault()[0]
    assert not path("vm2", task.archive_path).exists()
    assert not candidate_dir.exists()
    assert not path("vm3", task.extract_path).exists()
