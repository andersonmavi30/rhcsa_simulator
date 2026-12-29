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
