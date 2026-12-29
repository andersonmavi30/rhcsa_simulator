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


def test_baseos_appstream_repolist_accepts_nonzero_with_stdout():
    from tasks.repos import ConfigureBaseOSAppStreamTask

    task = ConfigureBaseOSAppStreamTask().generate(
        baseos_repo_id="local-baseos",
        appstream_repo_id="local-appstream",
        baseos_url="file:///mnt/iso/BaseOS",
        appstream_url="file:///mnt/iso/AppStream",
    )
    repolist_out = (
        "repo id          repo name\n"
        "local-baseos     Local BaseOS\n"
        "local-appstream  Local AppStream\n"
    )
    res = grade(task, {("dnf", "repolist"): (1, repolist_out)})
    by_name = {c.name: c for c in res.checks}
    assert by_name["repos_visible"].passed is True
    assert by_name["repos_visible"].points == 3

    empty_res = grade(task, {("dnf", "repolist"): (1, "")})
    empty_by_name = {c.name: c for c in empty_res.checks}
    assert empty_by_name["repos_visible"].passed is False
    assert empty_by_name["repos_visible"].points == 0

    from core.lab_machine import RemoteOutput

    stderr_res = grade(task, {("dnf", "repolist"): (1, RemoteOutput("", repolist_out))})
    stderr_by_name = {c.name: c for c in stderr_res.checks}
    assert stderr_by_name["repos_visible"].passed is True
    assert stderr_by_name["repos_visible"].points == 3
