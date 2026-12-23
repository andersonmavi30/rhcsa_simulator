from unittest.mock import patch

from core.execution_target import lab_target, local_target


def test_local_target_executes_locally():
    target = local_target()

    result = target.run(["printf", "local-ok"])

    assert result.success is True
    assert result.stdout == "local-ok"


@patch("core.lab_machine.run")
def test_remote_target_executes_through_lab_machine(mock_run):
    mock_run.return_value = (0, "remote-ok\n")
    target = lab_target("10.10.30.17", user="root", name="vm2")

    result = target.run(["printf", "remote-ok"])

    assert result.success is True
    assert result.stdout == "remote-ok\n"
    mock_run.assert_called_once_with(
        "'printf' 'remote-ok'",
        host="10.10.30.17",
        user="root",
        timeout=120,
    )


@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_remote_target_does_not_execute_locally(mock_lab_run, mock_local_run):
    mock_lab_run.return_value = (0, "remote-ok\n")
    target = lab_target("10.10.30.17", name="vm2")

    result = target.run(["hostname"])

    assert result.success is True
    mock_lab_run.assert_called_once()
    mock_local_run.assert_not_called()

from types import SimpleNamespace
from core.execution_target import target_for_task


@patch("core.lab_machine.load_config")
@patch("core.nfs_server.load_config")
def test_normal_task_targets_vm2(mock_nfs_config, mock_lab_config):
    mock_nfs_config.return_value = None
    mock_lab_config.return_value = {
        "host": "10.10.30.17",
        "user": "root",
    }

    task = SimpleNamespace(
        requires_nfs_server=False,
        requires_lab_machine=False,
    )

    target, vm_id = target_for_task(task)

    assert vm_id == "vm2"
    assert target.is_remote is True
    assert target.host == "10.10.30.17"


@patch("core.lab_machine.load_config")
@patch("core.nfs_server.load_config")
def test_nfs_task_targets_vm3(mock_nfs_config, mock_lab_config):
    mock_nfs_config.return_value = {
        "host": "10.10.30.18",
        "user": "root",
    }
    mock_lab_config.return_value = {
        "host": "10.10.30.17",
        "user": "root",
    }

    task = SimpleNamespace(
        requires_nfs_server=True,
        requires_lab_machine=False,
    )

    target, vm_id = target_for_task(task)

    assert vm_id == "vm3"
    assert target.is_remote is True
    assert target.host == "10.10.30.18"


@patch("core.lab_machine.load_config")
@patch("core.nfs_server.load_config")
def test_missing_remote_config_falls_back_to_vm1(
    mock_nfs_config,
    mock_lab_config,
):
    mock_nfs_config.return_value = None
    mock_lab_config.return_value = None

    task = SimpleNamespace(
        requires_nfs_server=False,
        requires_lab_machine=False,
    )

    target, vm_id = target_for_task(task)

    assert vm_id == "vm1"
    assert target.is_remote is False
    assert target.name == "local"
