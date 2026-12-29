import shlex
from unittest.mock import patch

import pytest

from core.execution_target import lab_target
from core.validator import ValidationEngine
from tasks.services import StopAndDisableServiceTask
from tasks.firewall import RemoveServiceFromFirewallTask
from tasks.networking import ConfigureDHCPTask
from tasks.scheduling import CreateSystemCronTask


def grade(task, mapping):
    task.set_execution_target(lab_target("vm2"), "vm2")
    def fake(script, host=None, **kwargs):
        assert host == "vm2"
        return mapping.get(tuple(shlex.split(script)), (1, ""))
    with patch("core.lab_machine.run", side_effect=fake):
        return ValidationEngine().validate_task(task)


def test_stopped_disabled_explicit_nonzero_states():
    task = StopAndDisableServiceTask().generate(service="httpd")
    good = {("systemctl", "is-active", "httpd"): (3, "inactive"),
            ("systemctl", "is-enabled", "httpd"): (1, "disabled")}
    assert grade(task, good).passed
    assert not grade(task, {}).passed
    assert not grade(task, good | {("systemctl", "is-enabled", "httpd"): (1, "not-found")}).passed


def test_firewall_removal_requires_explicit_no_in_both_configs():
    task = RemoveServiceFromFirewallTask().generate(service="http", zone="public")
    cmd = ("firewall-cmd", "--zone=public", "--query-service=http")
    permanent = (cmd[0], "--permanent", *cmd[1:])
    assert grade(task, {cmd: (1, "no"), permanent: (1, "no")}).passed
    assert not grade(task, {cmd: (1, "no"), permanent: (255, "SSH failure")}).passed
    assert not grade(task, {}).passed


def test_dhcp_checks_disconnected_profile_without_touching_management_nic():
    task = ConfigureDHCPTask().generate()
    cmd = ("nmcli", "-t", "-f", "ALL", "connection", "show", task.connection_name)
    profile = "\n".join(["connection.interface-name:" + task.interface,
                         "connection.type:802-3-ethernet",
                         "ipv4.method:auto", "ipv4.addresses:", "ipv4.gateway:"])
    assert grade(task, {cmd: (0, profile)}).passed
    assert not grade(task, {cmd: (0, profile.replace("ipv4.method:auto", "ipv4.method:manual"))}).passed
    assert not grade(task, {cmd: (0, profile.replace("ipv4.addresses:", "ipv4.addresses:192.0.2.10/24"))}).passed


def test_system_cron_checks_same_active_line_and_exact_permissions(monkeypatch):
    from validators import file_validators
    monkeypatch.setattr(file_validators, "validate_file_permissions", lambda *a: True)
    monkeypatch.setattr(file_validators, "validate_file_ownership", lambda *a: True)
    task = CreateSystemCronTask().generate(command="/usr/bin/true", user="root")
    cmd = ("cat", f"/etc/cron.d/{task.job_name}")
    valid = f"{task.schedule} root /usr/bin/true"
    assert grade(task, {cmd: (0, valid)}).passed
    assert not grade(task, {cmd: (0, "# " + valid)}).passed
    assert not grade(task, {cmd: (0, valid.replace(" root ", " nobody "))}).passed


def test_explicit_vm3_never_falls_back_to_other_host():
    from types import SimpleNamespace
    from core.execution_target import target_for_task
    task = SimpleNamespace(execution_role="rescue_vm", requires_nfs_server=False)
    with patch("core.nfs_server.load_config", return_value={}), patch("core.lab_machine.load_config", return_value={"host": "vm2"}):
        with pytest.raises(RuntimeError, match="VM3"):
            target_for_task(task)


def test_persistence_transport_error_overrides_false_positive():
    from types import SimpleNamespace
    from core.post_reboot_validator import PostRebootValidator
    target = lab_target("vm2")
    def validate():
        target.run_script("true")
        return SimpleNamespace(passed=True, score=5)
    task = SimpleNamespace(id="test", points=5, execution_target=target, validate_persistence=validate)
    with patch("core.lab_machine.run", return_value=(255, "SSH lost")):
        result = PostRebootValidator().validate(task, SimpleNamespace(passed=True, score=5))
    assert result.status == "vm_unavailable" and not result.passed


def test_baseos_appstream_repolist_rejects_nonzero_or_stderr(monkeypatch):
    from tasks.repos import ConfigureBaseOSAppStreamTask
    from core.lab_machine import RemoteOutput

    task = ConfigureBaseOSAppStreamTask().generate(
        repo_ids=("local-baseos", "local-appstream"),
        baseos_url="file:///mnt/iso/BaseOS",
        appstream_url="file:///mnt/iso/AppStream",
    )
    monkeypatch.setattr("core.target_fs.listdir", lambda _: ["local.repo"])
    content = ("[local-baseos]\nname=Local BaseOS\nbaseurl=file:///mnt/iso/BaseOS\nenabled=1\ngpgcheck=0\n"
               "[local-appstream]\nname=Local AppStream\nbaseurl=file:///mnt/iso/AppStream\nenabled=1\ngpgcheck=0\n")
    repolist_out = "repo id repo name\nlocal-baseos Local BaseOS\nlocal-appstream Local AppStream\n"
    query = ("dnf", "--noplugins", "-q", "repolist", "--enabled")
    fallback = ("dnf", "repolist", "--enabled")
    mapping = {("cat", "/etc/yum.repos.d/local.repo"): (0, content)}
    for rc, output in [(0, repolist_out), (1, repolist_out), (0, RemoteOutput("", repolist_out)),
                       (0, "rhel-baseos Local BaseOS\nrhel-appstream Local AppStream\n")]:
        res = grade(task, mapping | {query: (rc, output), fallback: (rc, output)})
        assert res.passed is (rc == 0 and output == repolist_out and not isinstance(output, RemoteOutput))


def test_corrupt_link_cannot_fall_back_to_controller(tmp_path, monkeypatch):
    from core import lab_machine
    from core.execution_target import target_for_task
    from tasks.repos import ConfigureRepoTask
    config = tmp_path / "lab_machine.conf"
    config.write_text("{invalid")
    monkeypatch.setattr(lab_machine, "CONFIG_PATH", str(config))
    with pytest.raises(RuntimeError, match="Invalid practice VM registration"):
        target_for_task(ConfigureRepoTask())

def test_nfs_only_registration_does_not_route_normal_tasks_to_server(monkeypatch):
    from core import lab_machine, task_gui
    from core.execution_target import target_for_task
    from tasks.repos import ConfigureBaseOSAppStreamTask
    from tasks.services import StopAndDisableServiceTask
    monkeypatch.setattr(lab_machine, "load_config", lambda: {
        "host": "nfs.fixture.invalid", "adopted_from": "nfs_server"})
    for task in (ConfigureBaseOSAppStreamTask(), StopAndDisableServiceTask()):
        task.set_execution_target(*target_for_task(task))
        assert task.vm_id == "vm1" and not task.execution_target.is_remote
        assert task_gui._target_host(task) != "nfs.fixture.invalid"


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_network_state_snapshot_and_restore_on_vm2(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.execution_target import use_execution_target
    from core.task_env import preserve_network_state
    from tasks.networking import CreateNewConnectionTask

    snapshot_out = (
        "ens192:11111111-2222-3333-4444-555555555555:802-3-ethernet:ens192:yes:10.10.30.17/27:10.10.30.1:10.10.30.1\n"
        "lo:99999999-8888-7777-6666-555555555555:loopback:lo:yes:127.0.0.1/8::\n"
    )
    mock_lab_run.return_value = (0, snapshot_out)

    task = CreateNewConnectionTask().generate(connection="office-net")
    assert task.requires_network_restore is True

    target = lab_target("10.10.30.17", name="vm2")
    task.set_execution_target(target, "vm2")

    with use_execution_target(target):
        with pytest.raises(RuntimeError, match="boom"):
            with preserve_network_state(task) as snap:
                assert "ens192" in snap
                raise RuntimeError("boom")

    commands = [tuple(shlex.split(call[0][0])) for call in mock_lab_run.call_args_list]
    assert commands[0] == (
        "nmcli", "-t", "-f",
        "NAME,UUID,TYPE,DEVICE,ACTIVE,IP4.ADDRESS,IP4.GATEWAY,IP4.DNS",
        "connection", "show",
    )
    assert ("nmcli", "connection", "down", "office-net") in commands
    assert ("nmcli", "connection", "delete", "office-net") in commands
    assert ("nmcli", "connection", "up", "ens192") in commands
    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()

    # Direct teardown_environment also cleans up the profile and reactivates ens192.
    mock_lab_run.reset_mock()
    task._network_snapshot = snapshot_out
    with use_execution_target(target):
        ok, _ = task.teardown_environment()
    assert ok is True
    td_commands = [tuple(shlex.split(call[0][0])) for call in mock_lab_run.call_args_list]
    assert ("nmcli", "connection", "down", "office-net") in td_commands
    assert ("nmcli", "connection", "delete", "office-net") in td_commands
    assert ("nmcli", "connection", "up", "ens192") in td_commands
    assert task._network_snapshot is None
