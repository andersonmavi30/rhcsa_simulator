"""All seven SSH exercises grade their assigned VM rather than VM1."""
import shlex
from unittest.mock import patch

import pytest

from core.execution_target import lab_target
from core.validator import ValidationEngine
from tasks.ssh import (GenerateSSHKeyTask, SSHAuthorizedKeysTask, SSHClientConfigTask,
                       SecureSSHDTask, SecureFileTransferTask, SCPDirectoryTransferTask,
                       SCPFromRemoteTask)
from validators.safe_executor import SafeCommandExecutor, SecurityError


def grade(task, mapping):
    task.set_execution_target(lab_target("vm2"), "vm2")
    calls = []
    def fake(script, host=None, **kwargs):
        assert host == "vm2"
        args = tuple(shlex.split(script))
        calls.append(args)
        return mapping.get(args, (1, "missing"))
    with patch("core.lab_machine.run", side_effect=fake), \
         patch("core.execution_target.subprocess.run") as local:
        res = ValidationEngine().validate_task(task)
        local.assert_not_called()
    return res, calls


@pytest.mark.parametrize("cls,params,source,dest,points", [
    (SecureFileTransferTask, {"src":"/etc/os-release","dest":"/tmp/push"}, "/etc/os-release", "/tmp/push", 8),
    (SCPFromRemoteTask, {"remote_src":"/etc/hostname","local_dest":"/tmp/pull"}, "/etc/hostname", "/tmp/pull", 10),
])
def test_scp_correct_content_and_wrong_or_unavailable(cls, params, source, dest, points):
    task = cls().generate(**params)
    mapping = {("test","-f",dest):(0,""), ("test","-s",dest):(0,""),
               ("cmp","-s","--",source,dest):(0,"")}
    res, calls = grade(task, mapping)
    assert res.passed and res.score == points
    for code in (1, 255):
        res, _ = grade(task, dict(mapping, **{}) | {("cmp","-s","--",source,dest):(code,"error")})
        assert not res.passed and 0 < res.score < points
    res, _ = grade(task, {})
    assert not res.passed and res.score == 0


def test_scp_directory_must_match_and_have_two_files():
    task = SCPDirectoryTransferTask().generate(src="/tmp/source",dest="/tmp/dest")
    mapping = {("test","-d","/tmp/dest"):(0,""),
               ("find","/tmp/source","-type","f","-print"):(0,"a\nb\n"),
               ("diff","-qr","--","/tmp/source","/tmp/dest"):(0,"")}
    assert grade(task,mapping)[0].score == 10
    for wrong in ({("diff","-qr","--","/tmp/source","/tmp/dest"):(1,"different")},
                  {("find","/tmp/source","-type","f","-print"):(0,"a\n")}):
        assert not grade(task,mapping | wrong)[0].passed


def test_keygen_matches_algorithm_pair_permissions_and_owner():
    task = GenerateSSHKeyTask().generate(type="ed25519",key_path="/root/.ssh/id_rhcsa_test")
    key=task.key_path
    mapping={("test","-f",key):(0,""), ("stat","-c","%a",key):(0,"600"),
             ("stat","-c","%a","/root/.ssh"):(0,"700"),
             ("stat","-c","%U",key,key+".pub"):(0,"root\nroot"),
             ("ssh-keygen","-y","-P","","-f",key):(0,"ssh-ed25519 AAAA"),
             ("cat","--",key+".pub"):(0,"ssh-ed25519 AAAA comment")}
    assert grade(task,mapping)[0].passed
    assert not grade(task,mapping | {("cat","--",key+".pub"):(0,"ssh-ed25519 BBBB")})[0].passed
    assert not grade(task,mapping | {("stat","-c","%a",key):(0,"644")})[0].passed


def test_authorized_keys_exact_requested_key_and_permissions():
    task=SSHAuthorizedKeysTask().generate(user="student",source="/tmp/key.pub")
    d=task.ssh_dir; a=task.auth_keys
    mapping={("test","-d",d):(0,""),
             ("cat","--","/tmp/key.pub"):(0,"ssh-ed25519 AAAA source"),
             ("cat","--",a):(0,'from="localhost" ssh-ed25519 AAAA candidate'),
             ("stat","-c","%a",d):(0,"700"), ("stat","-c","%a",a):(0,"600"),
             ("stat","-c","%U",d,a):(0,"student\nstudent")}
    assert grade(task,mapping)[0].score == 10
    assert not grade(task,mapping | {("cat","--",a):(0,"ssh-ed25519 BBBB other")})[0].passed
    assert not grade(task,mapping | {("stat","-c","%a",a):(0,"644")})[0].passed


def test_client_alias_requires_correct_values_in_own_block():
    task=SSHClientConfigTask().generate(alias="web",hostname="localhost",user="root")
    p=task.config_path
    mapping={("cat","--",p):(0,"Host web\n  HostName localhost\n  User root\n"),
             ("stat","-c","%a",p):(0,"600")}
    assert grade(task,mapping)[0].passed
    assert not grade(task,mapping | {("cat","--",p):(0,"Host web\n User root\nHost other\n HostName localhost\n")})[0].passed


def test_remote_root_hardening_preserves_controller_key_access():
    task=SecureSSHDTask().generate()
    task.set_execution_target(lab_target("vm2",user="root"),"vm2")
    task.resolve_target_resources()
    assert "prohibit-password" in task.description and "PermitRootLogin no" not in task.description
    mapping={("sshd","-T"):(0,"permitrootlogin prohibit-password\npasswordauthentication no\npubkeyauthentication yes"),
             ("systemctl","is-active","sshd"):(0,"active")}
    assert grade(task,mapping)[0].passed
    assert not grade(task,mapping | {("sshd","-T"):(0,"permitrootlogin no\npasswordauthentication no\npubkeyauthentication yes")})[0].passed
    assert not grade(task,mapping | {("sshd","-T"):(255,"disconnected")})[0].passed


def test_validator_allowlist_does_not_allow_key_writes_or_arbitrary_diff_options():
    ex=SafeCommandExecutor()
    for command in (["ssh-keygen","-t","rsa","-f","/tmp/key"],
                    ["diff","--output=/tmp/result","a","b"], ["cmp","-s","a","b"]):
        with pytest.raises(SecurityError):
            ex._validate_command_security(command)


def test_local_copy_and_key_validation_with_real_commands(tmp_path):
    import getpass
    import shutil
    import subprocess
    from core.execution_target import local_target
    src=tmp_path/"source"
    dst=tmp_path/"dest"
    src.write_text("correct payload\n")
    dst.write_text("different payload\n")
    task=SecureFileTransferTask().generate(src=str(src),dest=str(dst))
    task.set_execution_target(local_target(),"vm1")
    assert not ValidationEngine().validate_task(task).passed
    shutil.copyfile(src,dst)
    assert ValidationEngine().validate_task(task).passed
    if shutil.which("ssh-keygen") is None:
        pytest.skip("ssh-keygen not installed")
    directory=tmp_path/"ssh"
    directory.mkdir(mode=0o700)
    key=directory/"id_rhcsa"
    subprocess.run(["ssh-keygen","-q","-t","ed25519","-N","","-f",str(key)],check=True)
    key_task=GenerateSSHKeyTask().generate(type="ed25519",user=getpass.getuser(),key_path=str(key))
    key_task.set_execution_target(local_target(),"vm1")
    assert ValidationEngine().validate_task(key_task).passed
    key.chmod(0o644)
    assert not ValidationEngine().validate_task(key_task).passed


def test_secure_sshd_backup_and_restore_on_vm2():
    from core.task_env import setup_task, teardown_task

    task = SecureSSHDTask().generate()
    assert task.requires_ssh_restore is True
    target = lab_target("10.10.30.17", name="vm2")
    backup = "/var/tmp/rhcsa-ssh-backup-ssh_sshd_001"
    recorded = []

    def fake_run(script, host=None, **kwargs):
        assert host == "10.10.30.17"
        recorded.append(tuple(shlex.split(script)))
        return 0, ""

    with patch("core.execution_target.target_for_task", return_value=(target, "vm2")), \
         patch("core.remote_network_storage.record_task"), \
         patch("core.remote_storage.record_swap_file"), \
         patch("core.task_sanity.check_task", return_value=None), \
         patch("core.lab_machine.run", side_effect=fake_run), \
         patch("core.execution_target.subprocess.run") as local_run:
        state = setup_task(task, verbose=False)
        assert state["ssh_backup"] == backup
        assert task._ssh_backup == backup
        assert recorded == [
            ("mkdir", "-p", f"{backup}/sshd_config.d"),
            ("cp", "/etc/ssh/sshd_config", f"{backup}/sshd_config"),
            ("cp", "-a", "/etc/ssh/sshd_config.d/.", f"{backup}/sshd_config.d/"),
        ]

        recorded.clear()
        teardown_task(task, state, verbose=False)
        assert task._ssh_backup is None
        assert recorded == [
            ("cp", f"{backup}/sshd_config", "/etc/ssh/sshd_config"),
            ("rm", "-rf", "/etc/ssh/sshd_config.d"),
            ("mkdir", "-p", "/etc/ssh/sshd_config.d"),
            ("cp", "-a", f"{backup}/sshd_config.d/.", "/etc/ssh/sshd_config.d/"),
            ("sshd", "-t"),
            ("systemctl", "reload", "sshd"),
            ("rm", "-rf", backup),
        ]
        local_run.assert_not_called()

    # Backup failure marks task unavailable without crashing.
    fail_task = SecureSSHDTask().generate()
    with patch("core.execution_target.target_for_task", return_value=(target, "vm2")), \
         patch("core.remote_network_storage.record_task"), \
         patch("core.remote_storage.record_swap_file"), \
         patch("core.lab_machine.run", return_value=(1, "permission denied")):
        fail_state = setup_task(fail_task, verbose=False)
    assert fail_state["unavailable"] is True
    assert fail_task._environment_prepared is False
    assert "SSH backup failed" in fail_task._resource_error
