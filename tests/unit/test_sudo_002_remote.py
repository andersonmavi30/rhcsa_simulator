"""Unit tests for ConfigureSudoTask (sudo_002) remote ExecutionTarget routing."""

import shlex
from unittest.mock import patch

from core.execution_target import lab_target, use_execution_target
from tasks.users_groups import ConfigureSudoTask
from validators.safe_executor import SafeCommandExecutor


def test_sudo_dropin_commands_are_allowed_by_safe_executor():
    executor = SafeCommandExecutor()
    assert executor.can_execute(
        ["find", "/etc/sudoers.d", "-maxdepth", "1", "-type", "f"]
    )
    assert executor.can_execute(["cat", "/etc/sudoers.d/operator42"])


def test_sudo_002_routes_dropin_check_to_remote_target():
    task = ConfigureSudoTask().generate(
        username="operator42",
        nopasswd=True,
        commands="/usr/bin/systemctl, /usr/bin/journalctl",
    )

    commands_seen = []

    def fake_remote_run(script, host=None, user="root", timeout=120):
        args = shlex.split(script)
        commands_seen.append((host, args))
        if args == ["id", "operator42"]:
            return 0, "uid=1001(operator42) gid=1001(operator42)"
        if args == ["sudo", "-l", "-U", "operator42"]:
            return 0, (
                "User operator42 may run the following commands on vm2:\n"
                "    (ALL) NOPASSWD: /usr/bin/systemctl, /usr/bin/journalctl"
            )
        if args == ["find", "/etc/sudoers.d", "-maxdepth", "1", "-type", "f"]:
            return 0, "/etc/sudoers.d/.ignored\n/etc/sudoers.d/operator42"
        if args == ["cat", "/etc/sudoers.d/operator42"]:
            return 0, "# header\noperator42 ALL=(ALL) NOPASSWD: /usr/bin/systemctl, /usr/bin/journalctl"
        if args == ["visudo", "-c"]:
            return 0, "/etc/sudoers: parsed OK"
        return 1, f"unexpected: {args}"

    target = lab_target("10.10.30.17", name="vm2")
    with patch("core.lab_machine.run", side_effect=fake_remote_run) as mock_run:
        with use_execution_target(target):
            result = task.validate()

    assert result.passed is True
    assert result.score == 12
    assert all(host == "10.10.30.17" for host, _ in commands_seen)
    assert ["find", "/etc/sudoers.d", "-maxdepth", "1", "-type", "f"] in [
        a for _, a in commands_seen
    ]
    assert ["cat", "/etc/sudoers.d/operator42"] in [a for _, a in commands_seen]
    assert ["cat", "/etc/sudoers.d/.ignored"] not in [a for _, a in commands_seen]
    assert mock_run.call_count == 5


def test_sudo_002_ignores_commented_rule_in_dropin():
    task = ConfigureSudoTask().generate(
        username="operator42",
        nopasswd=False,
        commands="ALL",
    )

    def fake_remote_run(script, host=None, user="root", timeout=120):
        args = shlex.split(script)
        if args == ["id", "operator42"]:
            return 0, "uid=1001(operator42) gid=1001(operator42)"
        if args == ["sudo", "-l", "-U", "operator42"]:
            return 0, (
                "User operator42 may run the following commands on vm2:\n"
                "    (ALL) ALL"
            )
        if args == ["find", "/etc/sudoers.d", "-maxdepth", "1", "-type", "f"]:
            return 0, "/etc/sudoers.d/operator42"
        if args == ["cat", "/etc/sudoers.d/operator42"]:
            return 0, "# operator42 ALL=(ALL) ALL"
        if args == ["visudo", "-c"]:
            return 0, "/etc/sudoers: parsed OK"
        return 1, f"unexpected: {args}"

    target = lab_target("10.10.30.17", name="vm2")
    with patch("core.lab_machine.run", side_effect=fake_remote_run):
        with use_execution_target(target):
            result = task.validate()

    dropin_check = next(c for c in result.checks if c.name == "sudo_dropin")
    assert dropin_check.passed is False
    assert dropin_check.points == 0
    assert result.score == 10
    assert result.passed is True


def test_sudo_002_handles_missing_sudoers_d_gracefully():
    task = ConfigureSudoTask().generate(
        username="operator42",
        nopasswd=True,
        commands="ALL",
    )

    def fake_remote_run(script, host=None, user="root", timeout=120):
        args = shlex.split(script)
        if args == ["id", "operator42"]:
            return 0, "uid=1001(operator42) gid=1001(operator42)"
        if args == ["sudo", "-l", "-U", "operator42"]:
            return 0, (
                "User operator42 may run the following commands on vm2:\n"
                "    (ALL) NOPASSWD: ALL"
            )
        if args == ["find", "/etc/sudoers.d", "-maxdepth", "1", "-type", "f"]:
            return 1, "find: '/etc/sudoers.d': No such file or directory"
        if args == ["visudo", "-c"]:
            return 0, "/etc/sudoers: parsed OK"
        return 1, f"unexpected: {args}"

    target = lab_target("10.10.30.17", name="vm2")
    with patch("core.lab_machine.run", side_effect=fake_remote_run):
        with use_execution_target(target):
            result = task.validate()

    dropin_check = next(c for c in result.checks if c.name == "sudo_dropin")
    assert dropin_check.passed is False
    assert dropin_check.points == 0
    assert result.score == 10
