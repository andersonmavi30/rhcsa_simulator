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


NM_LIST = ("nmcli", "-t", "-f", "NAME,UUID,TYPE,DEVICE,ACTIVE", "connection", "show")
MGMT_UUID = "11111111-2222-3333-4444-555555555555"
LO_UUID = "99999999-8888-7777-6666-555555555555"
LAB_UUID = "11111111-1111-1111-1111-111111111111"
OTHER_UUID = "22222222-2222-2222-2222-222222222222"


def _network_fixture(monkeypatch):
    from core.execution_target import lab_target
    from tasks.networking import CreateNewConnectionTask

    profiles = {
        MGMT_UUID: ("ens192", "802-3-ethernet", "ens192", "yes"),
        LO_UUID: ("lo", "loopback", "lo", "yes"),
        OTHER_UUID: ("inactive", "802-3-ethernet", "", "no"),
    }
    mutations = []
    failure = [None]

    def fake(script, host=None, **kwargs):
        assert host == "vm2"
        command = tuple(shlex.split(script))
        if command == NM_LIST:
            if failure[0] == "capture":
                return 2, "invalid fields"
            if failure[0] == "malformed":
                return 0, "invalid snapshot"
            return 0, "\n".join(
                ":".join((name, key, kind, device, active))
                for key, (name, kind, device, active) in profiles.items()
            )
        # A strict fake rejects name-based mutations and unknown list fields.
        assert command[:2] == ("nmcli", "connection")
        action, selector, key = command[2:5]
        assert selector == "uuid"
        mutations.append(command)
        if failure[0] == action:
            return 2, "mutation failed"
        name, kind, device, active = profiles[key]
        if action == "down":
            profiles[key] = (name, kind, "", "no")
        elif action == "delete":
            del profiles[key]
        elif action == "up":
            profiles[key] = (name, kind, command[-1], "yes")
        else:
            raise AssertionError(command)
        return 0, ""

    monkeypatch.setattr("core.lab_machine.run", fake)
    task = CreateNewConnectionTask().generate(connection="office-net")
    target = lab_target("vm2")
    task.set_execution_target(target, "vm2")
    return task, target, profiles, mutations, failure


def test_network_state_snapshot_and_restore_on_vm2(monkeypatch):
    from core.execution_target import use_execution_target
    from core.task_env import preserve_network_state

    task, target, profiles, mutations, _ = _network_fixture(monkeypatch)
    baseline = profiles.copy()
    with patch("core.execution_target.subprocess.run") as local, \
            patch("validators.safe_executor.subprocess.run") as local_validator:
        with use_execution_target(target):
            with pytest.raises(RuntimeError, match="boom"):
                with preserve_network_state(task):
                    profiles[LAB_UUID] = ("office-net", "dummy", "rhcsa101", "yes")
                    profiles[MGMT_UUID] = ("ens192", "802-3-ethernet", "", "no")
                    raise RuntimeError("boom")
        local.assert_not_called()
        local_validator.assert_not_called()
    assert profiles == baseline
    assert mutations == [
        ("nmcli", "connection", "down", "uuid", LAB_UUID),
        ("nmcli", "connection", "delete", "uuid", LAB_UUID),
        ("nmcli", "connection", "up", "uuid", MGMT_UUID, "ifname", "ens192"),
    ]
    assert task._network_snapshot is None


@pytest.mark.parametrize("reason", ["capture", "malformed", "same_name"])
def test_network_preparation_fails_closed(monkeypatch, reason):
    from core.execution_target import use_execution_target
    from core.task_env import preserve_network_state, restore_network_state

    task, target, profiles, mutations, failure = _network_fixture(monkeypatch)
    if reason == "same_name":
        profiles[OTHER_UUID] = ("office-net", "802-3-ethernet", "", "no")
    else:
        failure[0] = reason
    with use_execution_target(target):
        with pytest.raises(RuntimeError):
            with preserve_network_state(task):
                pytest.fail("Task must not start without a valid unique baseline")
        with pytest.raises(RuntimeError, match="No NetworkManager snapshot"):
            restore_network_state(None, [task.connection_name])
    assert not mutations
    assert task._network_snapshot is None


def test_network_cleanup_protects_inactive_existing_profile(monkeypatch):
    from core.execution_target import use_execution_target
    from core.task_env import snapshot_network_state, restore_network_state

    task, target, profiles, mutations, _ = _network_fixture(monkeypatch)
    profiles[OTHER_UUID] = ("office-net", "802-3-ethernet", "", "no")
    with use_execution_target(target):
        baseline = snapshot_network_state()
        restore_network_state(baseline, [task.connection_name])
    assert profiles[OTHER_UUID][0] == "office-net"
    assert not mutations


@pytest.mark.parametrize("reason", ["capture", "delete", "non_dummy", "ambiguous"])
def test_network_cleanup_rejects_unverified_or_failed_mutations(monkeypatch, reason):
    from core.execution_target import use_execution_target
    from core.task_env import prepare_network_state

    task, target, profiles, mutations, failure = _network_fixture(monkeypatch)
    with use_execution_target(target):
        prepare_network_state(task)
        profiles[LAB_UUID] = ("office-net", "dummy", "", "no")
        if reason == "non_dummy":
            profiles[LAB_UUID] = ("office-net", "802-3-ethernet", "", "no")
        elif reason == "ambiguous":
            profiles["33333333-3333-3333-3333-333333333333"] = profiles[LAB_UUID]
        else:
            failure[0] = reason
        with pytest.raises(RuntimeError):
            task.teardown_environment()
    assert task._network_snapshot is not None
    assert LAB_UUID in profiles
    if reason == "delete":
        assert mutations == [("nmcli", "connection", "delete", "uuid", LAB_UUID)]
    else:
        assert not mutations


def test_network_cleanup_empty_baseline_is_valid(monkeypatch):
    from core.execution_target import use_execution_target
    from core.task_env import prepare_network_state

    task, target, profiles, mutations, _ = _network_fixture(monkeypatch)
    profiles.clear()
    with use_execution_target(target):
        assert prepare_network_state(task) == ""
        profiles[LAB_UUID] = ("office-net", "dummy", "", "no")
        assert task.teardown_environment()[0]
    assert not profiles
    assert mutations == [("nmcli", "connection", "delete", "uuid", LAB_UUID)]


@pytest.mark.parametrize("reason", ["capture", "same_name"])
def test_normal_task_setup_refuses_unsafe_network_precondition(monkeypatch, reason):
    from core.task_env import setup_task, teardown_task

    task, target, profiles, mutations, failure = _network_fixture(monkeypatch)
    monkeypatch.setattr("core.execution_target.target_for_task", lambda _: (target, "vm2"))
    if reason == "capture":
        failure[0] = "capture"
    else:
        profiles[OTHER_UUID] = ("office-net", "dummy", "", "no")
    state = setup_task(task, verbose=False)
    assert state["unavailable"]
    assert task._resource_error
    teardown_task(task, state, verbose=False)
    assert not mutations


def test_normal_task_setup_and_teardown_restore_only_new_profile(monkeypatch):
    from core.task_env import setup_task, teardown_task

    task, target, profiles, mutations, _ = _network_fixture(monkeypatch)
    monkeypatch.setattr("core.execution_target.target_for_task", lambda _: (target, "vm2"))
    monkeypatch.setattr("core.task_sanity.check_task", lambda _: None)
    baseline = profiles.copy()
    state = setup_task(task, verbose=False)
    assert not state.get("unavailable")
    profiles[LAB_UUID] = ("office-net", "dummy", "rhcsa101", "yes")
    teardown_task(task, state, verbose=False)
    assert profiles == baseline
    assert task._network_snapshot is None
    assert mutations == [
        ("nmcli", "connection", "down", "uuid", LAB_UUID),
        ("nmcli", "connection", "delete", "uuid", LAB_UUID),
    ]
