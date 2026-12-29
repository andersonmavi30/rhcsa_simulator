"""Phase A / Step 5 unit tests: all 15 task categories respect ExecutionTarget."""

from unittest.mock import patch

import pytest

from core.execution_target import lab_target, local_target, target_for_task, use_execution_target
from core.validator import ValidationEngine
from tasks.registry import TaskRegistry
from validators.safe_executor import execute_safe


ALL_CATEGORY_PROBES = [
    ("users_groups", ["id", "root"]),
    ("services", ["systemctl", "is-active", "sshd"]),
    ("systemd_timers", ["systemctl", "list-timers"]),
    ("packages", ["rpm", "-q", "bash"]),
    ("networking", ["nmcli", "connection", "show"]),
    ("firewall", ["firewall-cmd", "--get-default-zone"]),
    ("selinux", ["getenforce"]),
    ("lvm", ["vgs", "--noheadings"]),
    ("partitioning", ["lsblk", "-no", "NAME"]),
    ("network_storage", ["cat", "/etc/fstab"]),
    ("ssh", ["sshd", "-t"]),
    ("scheduling", ["crontab", "-l", "-u", "root"]),
    ("time_services", ["timedatectl", "status"]),
    ("repos", ["dnf", "repolist"]),
    ("flatpak", ["cat", "/etc/os-release"]),
    ("boot", ["systemctl", "get-default"]),
    ("boot_recovery", ["test", "-f", "/boot/grub2/grub.cfg"]),
]

REQUIRED_CONTRACT_KEYS = {
    "task_id",
    "session_id",
    "vm_target",
    "expected_state",
    "setup_state",
    "fault_state",
    "score_before_reboot",
    "runtime_validator",
    "post_reboot_validator",
    "requires_reboot",
    "persistence_checks",
}

VALID_PERSISTENCE_CLASSES = {
    "runtime_only",
    "persistent_without_reboot",
    "persistent_with_reboot",
    "remote",
}


@pytest.mark.parametrize("category,probe_cmd", ALL_CATEGORY_PROBES)
@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_category_remote_target_never_executes_locally(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
    category,
    probe_cmd,
):
    mock_lab_run.return_value = (0, "remote-output")
    vm_name = "vm3" if category == "network_storage" else "vm2"
    vm_host = "10.10.30.18" if vm_name == "vm3" else "10.10.30.17"
    target = lab_target(vm_host, name=vm_name)

    with use_execution_target(target):
        result = execute_safe(probe_cmd)

    assert result.success is True
    assert result.stdout == "remote-output"
    mock_lab_run.assert_called_once()
    assert mock_lab_run.call_args.kwargs["host"] == vm_host
    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


@pytest.mark.parametrize("category,probe_cmd", ALL_CATEGORY_PROBES)
@patch("core.lab_machine.run")
@patch("validators.safe_executor.subprocess.run")
def test_category_local_target_executes_locally(
    mock_executor_local_run,
    mock_lab_run,
    category,
    probe_cmd,
):
    class _Proc:
        returncode = 0
        stdout = "local-output"
        stderr = ""

    mock_executor_local_run.return_value = _Proc()
    target = local_target()

    with use_execution_target(target):
        result = execute_safe(probe_cmd)

    assert result.success is True
    assert result.stdout == "local-output"
    mock_executor_local_run.assert_called_once()
    mock_lab_run.assert_not_called()


def test_every_registered_task_has_valid_persistence_contract_and_role():
    TaskRegistry.initialize()
    tasks = []
    for category in TaskRegistry.get_all_categories():
        for cls in TaskRegistry.get_tasks_by_category(category):
            tasks.append(cls())

    assert len(tasks) > 0

    with patch("core.lab_machine.load_config", return_value={"host": "10.10.30.17"}), \
         patch("core.nfs_server.load_config", return_value={"host": "10.10.30.18"}):
        for task in tasks:
            contract = task.get_persistence_contract(session_id="s1", vm_target="vm2")
            missing = REQUIRED_CONTRACT_KEYS - set(contract.keys())
            assert not missing, f"{task.id} missing contract keys: {missing}"
            assert contract["persistence_class"] in VALID_PERSISTENCE_CLASSES

            target, vm_id = target_for_task(task)
            if getattr(task, "requires_nfs_server", False):
                assert vm_id == ("vm2" if task.execution_role == "practice_vm" else "vm3")
            else:
                assert vm_id in ("vm1", "vm2", "vm3")
            assert target is not None
