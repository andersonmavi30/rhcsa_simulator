"""Bank-wide target and negative-evidence contract (no live system mutations).

Every registered class, including v9-only and Challenge, is generated at
multiple deterministic seeds and graded through the real ValidationEngine.
This is deliberately not a claim of a successful real RHEL exercise.
"""
import json
import random
import shlex
from unittest.mock import patch

import pytest

from core.execution_target import lab_target, use_execution_target
from core.validator import ValidationEngine
from tasks.registry import TaskRegistry
from validators.safe_executor import SafeCommandExecutor
from validators import file_validators

TaskRegistry.initialize()
BANK = [cls for category in TaskRegistry.get_all_categories()
        for cls in TaskRegistry.get_tasks_by_category(category)
        if not category.startswith("_")]


def _empty_target(script, host=None, **kwargs):
    assert host == "vm2.fixture.invalid"
    command = shlex.split(script)
    if command[:2] == ["python3", "-c"]:
        op, args, params = json.loads(command[3])
        # A missing practice file is not a transport error.
        if op in {"exists", "lexists", "isfile", "isdir", "islink", "access"}:
            reply = {"ok": True, "value": False}
        elif op == "which":
            reply = {"ok": True, "value": None}
        else:
            reply = {"ok": False, "errno": 2, "error": "file missing"}
        return 0, "RHCSA_FS:" + json.dumps(reply)
    return 1, ""


@pytest.fixture
def remote_bank(monkeypatch):
    monkeypatch.setattr("core.lab_machine.load_config", lambda: {"host": "vm2.fixture.invalid", "user": "root"})
    monkeypatch.setattr("core.nfs_server.load_config", lambda: {"host": "vm3.fixture.invalid", "exports": ["/exports/rhcsa/shared"]})
    monkeypatch.setattr("core.lab_machine.read_values", lambda *a, **k: (False, {}, "no evidence"))
    monkeypatch.setattr("core.lab_machine.run", _empty_target)
    def controller_loop_probe():
        raise AssertionError("Remote task must never enumerate controller loop devices")
    monkeypatch.setattr("utils.helpers.get_loop_devices", controller_loop_probe)


@pytest.mark.parametrize("task_class", BANK, ids=lambda cls: cls.__name__)
@pytest.mark.parametrize("seed", [17, 100, 207])
def test_every_task_generates_and_rejects_missing_evidence(task_class, seed, remote_bank):
    task = task_class()
    target = lab_target("vm2.fixture.invalid")
    task.set_execution_target(target, "vm2")
    rng = random.getstate()
    try:
        random.seed(seed)
        denied = []
        original_guard = SafeCommandExecutor._validate_command_security
        def audit_guard(executor, command):
            try:
                return original_guard(executor, command)
            except Exception as exc:
                denied.append((command, str(exc)))
                raise
        # Any direct local program during generation/validation is a defect.
        with patch("subprocess.run", side_effect=AssertionError("local execution forbidden")) as local, \
                patch.object(SafeCommandExecutor, "_validate_command_security", audit_guard):
            with use_execution_target(target):
                assert task.generate() is task
            assert task.description.strip() and task.hints
            result = ValidationEngine().validate_task(task)
            assert not result.passed, task.id
            assert 0 <= result.score <= result.max_score == task.points
            if task.requires_persistence:
                persistent = ValidationEngine().validate_persistence(task)
                assert not persistent.passed
            local.assert_not_called()
            assert not denied, f"{task.id}: legitimate validator commands blocked: {denied}"
    finally:
        random.setstate(rng)


@pytest.mark.parametrize("task_class", BANK, ids=lambda cls: cls.__name__)
def test_every_task_rejects_disconnected_target(task_class, remote_bank, monkeypatch):
    task = task_class()
    target = lab_target("vm2.fixture.invalid")
    task.set_execution_target(target, "vm2")
    with patch("subprocess.run", side_effect=AssertionError("local execution forbidden")) as local:
        with use_execution_target(target):
            task.generate()
        monkeypatch.setattr("core.lab_machine.run", lambda *a, **k: (255, "SSH unavailable"))
        result = ValidationEngine().validate_task(task)
        assert not result.passed, task.id
        assert 0 <= result.score <= result.max_score == task.points
        local.assert_not_called()


def test_registered_bank_contains_all_classes_and_unique_ids():
    assert len(BANK) >= 204
    ids = [cls().id for cls in BANK]
    assert len(ids) == len(set(ids))
    assert len({cls().category for cls in BANK}) == 26


@pytest.mark.parametrize("command", [
    ["tar", "-tf", "/tmp/archive.tar.gz"],
    ["restorecon", "-Rvn", "/var/www/html"],
    ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "http://localhost"],
    ["uname", "-r"], ["lsinitrd", "/boot/initramfs-6.12.0.img"],
    ["tuned-adm", "active"], ["tuned-adm", "list"],
    ["dnf", "--showduplicates", "list", "vim"],
    ["mountpoint", "-q", "/mnt/data"],
])
def test_required_readonly_commands_are_allowed(command):
    assert SafeCommandExecutor().can_execute(command)


@pytest.mark.parametrize("command", [
    ["tar", "-xf", "/tmp/archive.tar.gz"],
    ["restorecon", "-Rv", "/var/www/html"],
    ["curl", "-o", "/etc/passwd", "http://localhost"],
    ["tuned-adm", "profile", "throughput-performance"],
    ["dnf", "--showduplicates", "install", "vim"],
])
def test_new_command_whitelist_does_not_allow_mutation(command):
    assert not SafeCommandExecutor().can_execute(command)


@pytest.mark.parametrize("version", [9, 10])
@pytest.mark.parametrize("count", [6, 20, 25])
@pytest.mark.parametrize("seed", [17, 100, 207])
def test_exam_selection_configured_vm2_exact_count(version, count, seed, remote_bank):
    from config import settings
    original = settings.get_exam_version()
    rng = random.getstate()
    try:
        settings.set_exam_version(version)
        random.seed(seed)
        with patch("subprocess.run", side_effect=AssertionError("controller commands forbidden")) as local:
            tasks = TaskRegistry.generate_exam(count=count, disk_budget=0)
            local.assert_not_called()
        assert len(tasks) == len({task.id for task in tasks}) == count
        assert all(task.vm_id == "vm2" and task.disk_slots == 0 for task in tasks)
        assert all(task.exam_eligible and not task.challenge_only and not task.requires_reboot
                   and TaskRegistry.in_scope(type(task), version) for task in tasks)
    finally:
        settings.set_exam_version(original)
        random.setstate(rng)
