"""Step 5 technical audit tests: zero subprocess imports in tasks/ and remote fault/setup routing."""

from pathlib import Path
import re
from unittest.mock import patch

from core.execution_target import (
    lab_target,
    local_target,
    popen_detached,
    run_compat,
    use_execution_target,
)
from tasks.registry import TaskRegistry


def test_zero_subprocess_imports_remain_in_tasks_directory():
    tasks_dir = Path(__file__).resolve().parents[2] / "tasks"
    pattern = re.compile(r"^\s*(import\s+subprocess|from\s+subprocess)\b", re.MULTILINE)
    offenders = []

    for py_file in sorted(tasks_dir.rglob("*.py")):
        content = py_file.read_text(encoding="utf-8")
        if pattern.search(content):
            offenders.append(str(py_file.relative_to(tasks_dir.parent)))

    assert offenders == [], f"Unexpected subprocess imports in tasks/: {offenders}"


@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run", return_value=(0, "ok"))
def test_run_compat_routes_remotely_and_never_calls_local(mock_lab, mock_local):
    target = lab_target("10.10.30.17", name="vm2")
    with use_execution_target(target):
        res = run_compat(["systemctl", "restart", "chronyd"], capture_output=True, text=True)

    assert res.returncode == 0
    assert res.stdout == "ok"
    mock_lab.assert_called_once()
    assert mock_lab.call_args.kwargs["host"] == "10.10.30.17"
    mock_local.assert_not_called()


@patch("core.execution_target.subprocess.Popen")
@patch("core.lab_machine.run", return_value=(0, ""))
def test_popen_detached_routes_remotely_with_nohup(mock_lab, mock_popen):
    target = lab_target("10.10.30.17", name="vm2")
    with use_execution_target(target):
        res = popen_detached(["runuser", "-u", "apache", "--", "sleep", "600"])

    assert res.returncode == 0
    mock_lab.assert_called_once()
    script = mock_lab.call_args.args[0]
    assert script.startswith("nohup ")
    assert script.endswith(" >/dev/null 2>&1 &")
    mock_popen.assert_not_called()


@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run", return_value=(0, ""))
def test_local_target_still_executes_locally(mock_lab, mock_local):
    class _Proc:
        returncode = 0
        stdout = "local"
        stderr = ""

    mock_local.return_value = _Proc()
    with use_execution_target(local_target()):
        res = run_compat(["hostname"], capture_output=True, text=True)

    assert res.returncode == 0
    assert res.stdout == "local"
    mock_local.assert_called_once()
    mock_lab.assert_not_called()


def test_registry_has_26_categories_and_routes_network_storage_to_vm3():
    from core.execution_target import target_for_task

    TaskRegistry.initialize()
    cats = sorted(TaskRegistry.get_all_categories())
    assert len(cats) >= 26

    nfs_classes = TaskRegistry.get_tasks_by_category("network_storage")
    assert len(nfs_classes) > 0
    with patch("core.lab_machine.load_config", return_value={"host": "10.10.30.17"}), \
         patch("core.nfs_server.load_config", return_value={"host": "10.10.30.18"}):
        for cls in nfs_classes:
            task = cls()
            target, vm_id = target_for_task(task)
            if task.id in ("autofs_basic_001", "autofs_home_001"):
                assert vm_id == "vm2", f"{task.id} routed to {vm_id} instead of vm2"
                assert target.host == "10.10.30.17"
            else:
                assert vm_id == "vm3", f"{task.id} routed to {vm_id} instead of vm3"
                assert target.host == "10.10.30.18"
