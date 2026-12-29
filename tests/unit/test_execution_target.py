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


def test_execution_role_controller_always_targets_vm1():
    task = SimpleNamespace(
        execution_role="controller",
        requires_nfs_server=False,
        requires_lab_machine=False,
    )
    with patch("core.lab_machine.load_config", return_value={"host": "10.10.30.17"}), \
         patch("core.nfs_server.load_config", return_value={"host": "10.10.30.18"}):
        target, vm_id = target_for_task(task)

    assert vm_id == "vm1"
    assert target.is_remote is False


def test_execution_role_rescue_vm_targets_vm3():
    task = SimpleNamespace(
        execution_role="rescue_vm",
        requires_nfs_server=False,
        requires_lab_machine=False,
    )
    with patch("core.lab_machine.load_config", return_value={"host": "10.10.30.17"}), \
         patch("core.nfs_server.load_config", return_value={"host": "10.10.30.18"}):
        target, vm_id = target_for_task(task)

    assert vm_id == "vm3"
    assert target.is_remote is True
    assert target.host == "10.10.30.18"


@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_safe_command_routes_allowed_remote_command_without_local_exec(
    mock_lab_run,
    mock_local_run,
):
    mock_lab_run.return_value = (0, "active")
    target = lab_target("10.10.30.17", name="vm2")

    result = target.safe_command("systemctl is-active sshd")

    assert result.success is True
    assert result.stdout == "active"
    mock_lab_run.assert_called_once_with(
        "'systemctl' 'is-active' 'sshd'",
        host="10.10.30.17",
        user="root",
        timeout=120,
    )
    mock_local_run.assert_not_called()


@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_safe_command_blocks_disallowed_remote_commands(
    mock_lab_run,
    mock_local_run,
):
    target = lab_target("10.10.30.17", name="vm2")

    for cmd in (
        ["rm", "-rf", "/tmp/x"],
        ["systemctl", "stop", "sshd"],
        ["nmcli", "con", "delete", "eth0"],
        ["firewall-cmd", "--permanent", "--add-port=8080/tcp"],
    ):
        result = target.safe_command(cmd)
        assert result.success is False
        assert result.returncode == -1

    mock_lab_run.assert_not_called()
    mock_local_run.assert_not_called()


@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_safe_command_uses_shlex_for_quoted_strings(mock_lab_run, mock_local_run):
    mock_lab_run.return_value = (0, "match")
    target = lab_target("10.10.30.17", name="vm2")

    result = target.safe_command("grep 'foo bar' /etc/hosts")

    assert result.success is True
    mock_lab_run.assert_called_once_with(
        "'grep' 'foo bar' '/etc/hosts'",
        host="10.10.30.17",
        user="root",
        timeout=120,
    )
    mock_local_run.assert_not_called()


def test_safe_command_rejects_unclosed_quotes():
    target = lab_target("10.10.30.17", name="vm2")
    result = target.safe_command("grep 'unclosed /etc/hosts")

    assert result.success is False
    assert result.returncode == -1


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_execute_safe_respects_active_remote_target(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.execution_target import get_active_target, use_execution_target
    from validators.safe_executor import execute_safe

    mock_lab_run.return_value = (0, "uid=1000(test)")
    target = lab_target("10.10.30.17", name="vm2")

    assert get_active_target() is None
    with use_execution_target(target):
        assert get_active_target() is target
        result = execute_safe(["id", "test"])
    assert get_active_target() is None

    assert result.success is True
    mock_lab_run.assert_called_once()
    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_delete_user_task_lifecycle_never_touches_local_vm1(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.validator import ValidationEngine
    from tasks.users_groups import DeleteUserTask

    task = DeleteUserTask()
    task.generate(username="olduser99", remove_home=True)
    target = lab_target("10.10.30.17", name="vm2")
    task.set_execution_target(target, vm_id="vm2")

    # setup_environment: id returns 1 (absent), useradd returns 0 (created)
    mock_lab_run.side_effect = [
        (1, "no such user"),
        (0, ""),
        (1, "no such user"),   # validate: id -> deleted
        (1, "missing"),        # validate: home dir gone
        (0, ""),               # teardown: userdel -r
    ]

    ok, _msg = task.setup_environment()
    assert ok is True
    assert task._setup_created_user is True

    result = ValidationEngine().validate_task(task)
    assert result.passed is True

    task.teardown_environment()
    assert task._setup_created_user is False

    assert mock_lab_run.call_count >= 3
    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_env_setup_backup_and_remove_paths_route_remotely(
    mock_lab_run,
    mock_local_run,
):
    from core.execution_target import use_execution_target
    from tasks import env_setup

    target = lab_target("10.10.30.17", name="vm2")
    import json, shlex
    def reply(script, **kwargs):
        command = shlex.split(script)
        if command[0] != "python3":
            return 0, ""
        op, args, _ = json.loads(command[3])
        value = (args[0] == "/tmp/sample") if op == "lexists" else False if op == "isdir" else None
        return 0, "RHCSA_FS:" + json.dumps({"ok": True, "value": value})
    mock_lab_run.side_effect = reply

    with patch("tasks.env_setup._save") as mock_save, \
         use_execution_target(target):
        ok_bak, _ = env_setup.backup_paths("t_bak", ["/tmp/sample"])
        ok_rm, _ = env_setup.remove_paths("t_rm", ["/tmp/output"])

    assert ok_bak is True
    assert ok_rm is True
    mock_save.assert_called_once()
    assert mock_lab_run.call_count >= 3
    mock_local_run.assert_not_called()


@patch("core.lab_machine.load_config")
@patch("core.nfs_server.load_config")
def test_exam_assign_execution_targets_routes_vm2_and_vm3(
    mock_nfs_config,
    mock_lab_config,
):
    from core.exam import ExamSession
    from tasks.base import SimpleTask

    mock_lab_config.return_value = {"host": "10.10.30.17", "user": "root"}
    mock_nfs_config.return_value = {"host": "10.10.30.18", "user": "root"}

    normal_task = SimpleTask("t_normal", "users_groups", "easy", 5)
    nfs_task = SimpleTask("t_nfs", "network_storage", "exam", 10)
    nfs_task.requires_nfs_server = True

    session = ExamSession.__new__(ExamSession)
    session.tasks = [normal_task, nfs_task]
    session._assign_execution_targets()

    assert normal_task.vm_id == "vm2"
    assert normal_task.execution_target.is_remote is True
    assert normal_task.execution_target.host == "10.10.30.17"

    assert nfs_task.vm_id == "vm3"
    assert nfs_task.execution_target.is_remote is True
    assert nfs_task.execution_target.host == "10.10.30.18"


@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_recovery_cleanup_binds_task_execution_target(
    mock_lab_run,
    mock_local_run,
):
    from core.execution_target import get_active_target
    from core.recovery_cleanup import RecoveryCleanup
    from tasks.base import SimpleTask

    seen = {}

    class RemoteCleanupTask(SimpleTask):
        def teardown_environment(self):
            seen["target"] = get_active_target()
            return True, "ok"

    task = RemoteCleanupTask("t_clean", "users_groups", "easy", 5)
    target = lab_target("10.10.30.17", name="vm2")
    task.set_execution_target(target, vm_id="vm2")

    res = RecoveryCleanup().cleanup(task, post_reboot_validation_complete=True)

    assert res.success is True
    assert seen["target"] is target
    mock_local_run.assert_not_called()


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_configure_sudo_dropin_check_runs_remotely_via_execute_safe(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.validator import ValidationEngine
    from tasks.users_groups import ConfigureSudoTask

    task = ConfigureSudoTask()
    task.generate(username="sudoer42", allowed_cmds="/usr/bin/systemctl", nopasswd=True)
    target = lab_target("10.10.30.17", name="vm2")
    task.set_execution_target(target, vm_id="vm2")

    mock_lab_run.side_effect = [
        (0, "uid=1001(sudoer42)"),                                        # id sudoer42
        (0, "User sudoer42 may run the following commands on host:\n"
            "    (ALL) NOPASSWD: /usr/bin/systemctl"),                    # sudo -l -U
        (0, "/etc/sudoers.d/sudoer42:sudoer42 ALL=(ALL) NOPASSWD: ALL"),  # grep -R /etc/sudoers.d
        (0, "/etc/sudoers: parsed OK"),                                   # visudo -c
    ]

    result = ValidationEngine().validate_task(task)
    dropin_check = next(c for c in result.checks if c.name == "sudo_dropin")
    assert dropin_check.passed is True
    assert dropin_check.points == 2

    called_scripts = [call.args[0] for call in mock_lab_run.call_args_list]
    assert any(
        "'grep' '-R' '--' '^sudoer42[[:space:]]' '/etc/sudoers.d'" in s
        for s in called_scripts
    )
    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_password_aging_validates_inactive_days_from_shadow(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.validator import ValidationEngine
    from tasks.users_groups import SetPasswordAgingTask

    chage_output = "\n".join([
        "Last password change\t\t\t: Dec 01, 2026",
        "Password expires\t\t\t: Mar 01, 2027",
        "Password inactive\t\t\t: Mar 15, 2027",
        "Account expires\t\t\t\t: never",
        "Minimum number of days between password change\t: 7",
        "Maximum number of days between password change\t: 90",
        "Number of days of warning before password expires\t: 14",
    ])

    def _run_case(awk_result):
        task = SetPasswordAgingTask()
        task.generate(
            username="aginguser1",
            max_days=90,
            min_days=7,
            warn_days=14,
            inactive_days=14,
            force_change=False,
        )
        task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")
        mock_lab_run.side_effect = [
            (0, "uid=1002(aginguser1)"),
            (0, chage_output),
            awk_result,
        ]
        result = ValidationEngine().validate_task(task)
        return next(c for c in result.checks if c.name == "inactive_days")

    # 1. Numeric match in /etc/shadow field 7
    ok_check = _run_case((0, "14\n"))
    assert ok_check.passed is True
    assert ok_check.points == 2
    assert ok_check.message == "Inactive password period: 14 days"

    # 2. Unset/mismatch
    unset_check = _run_case((0, "\n"))
    assert unset_check.passed is False
    assert unset_check.points == 0
    assert "unset" in unset_check.message

    # 3. Read failure
    err_check = _run_case((1, "permission denied"))
    assert err_check.passed is False
    assert err_check.points == 0
    assert "/etc/shadow" in err_check.message

    # 4. Dynamic max points match enabled checks
    task_no_force = SetPasswordAgingTask().generate(username="u1", force_change=False)
    task_force = SetPasswordAgingTask().generate(username="u2", force_change=True)
    assert task_no_force.points == 11
    assert task_force.points == 12

    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_full_firewall_setup_checks_runtime_config_remotely(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.validator import ValidationEngine
    from tasks.firewall import FullFirewallSetupTask

    def _run_case(runtime_responses):
        task = FullFirewallSetupTask()
        task.generate(
            zone="trusted",
            services=["http", "https"],
            ports=[("1514", "udp"), ("3306", "tcp")],
        )
        task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")
        mock_lab_run.side_effect = [
            (0, "active"),    # systemctl is-active firewalld
            (0, "enabled"),   # systemctl is-enabled firewalld
            (0, "trusted"),   # firewall-cmd --get-default-zone
            (0, "yes"),       # permanent service http
            (0, "yes"),       # permanent service https
            (0, "yes"),       # permanent port 1514/udp
            (0, "yes"),       # permanent port 3306/tcp
            *runtime_responses,
        ]
        result = ValidationEngine().validate_task(task)
        return result, next(c for c in result.checks if c.name == "firewall_runtime")

    # All runtime queries return yes -> PASS (3 pts, total 20/20)
    ok_result, ok_check = _run_case([(0, "yes"), (0, "yes"), (0, "yes"), (0, "yes")])
    assert ok_check.passed is True
    assert ok_check.points == 3
    assert ok_result.score == 20
    assert ok_result.max_score == 20

    # One runtime query returns no -> FAIL (0 pts, total 17/20)
    fail_result, fail_check = _run_case([(0, "yes"), (0, "yes"), (0, "no"), (0, "yes")])
    assert fail_check.passed is False
    assert fail_check.points == 0
    assert fail_result.score == 17

    # 3 services + 1 port still sums cleanly to 20/20 (4 + 3 + 2+2+2 + 4 + 3)
    task_3_1 = FullFirewallSetupTask()
    task_3_1.generate(
        zone="public",
        services=["http", "https", "ssh"],
        ports=[("8080", "tcp")],
    )
    task_3_1.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")
    mock_lab_run.side_effect = [
        (0, "active"),
        (0, "enabled"),
        (0, "public"),
        (0, "yes"), (0, "yes"), (0, "yes"),  # 3 permanent services
        (0, "yes"),                          # 1 permanent port
        (0, "yes"), (0, "yes"), (0, "yes"),  # 3 runtime services
        (0, "yes"),                          # 1 runtime port
    ]
    res_3_1 = ValidationEngine().validate_task(task_3_1)
    assert res_3_1.score == 20
    assert res_3_1.max_score == 20

    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


def test_dnf_group_list_is_allowed():
    from validators.safe_executor import SafeCommandExecutor

    executor = SafeCommandExecutor()
    executor._validate_command_security(["dnf", "group", "list"])


def test_dnf_group_info_is_allowed():
    from validators.safe_executor import SafeCommandExecutor

    executor = SafeCommandExecutor()
    executor._validate_command_security(["dnf", "group", "info", "System Tools"])


def test_dnf_group_install_is_blocked():
    import pytest
    from validators.safe_executor import SafeCommandExecutor, SecurityError

    executor = SafeCommandExecutor()
    with pytest.raises(SecurityError):
        executor._validate_command_security(
            ["dnf", "group", "install", "System Tools"]
        )


def test_dnf_group_remove_is_blocked():
    import pytest
    from validators.safe_executor import SafeCommandExecutor, SecurityError

    executor = SafeCommandExecutor()
    with pytest.raises(SecurityError):
        executor._validate_command_security(
            ["dnf", "group", "remove", "System Tools"]
        )


def test_dnf_group_upgrade_and_bare_group_are_blocked():
    import pytest
    from validators.safe_executor import SafeCommandExecutor, SecurityError

    executor = SafeCommandExecutor()
    with pytest.raises(SecurityError):
        executor._validate_command_security(
            ["dnf", "group", "upgrade", "System Tools"]
        )
    with pytest.raises(SecurityError):
        executor._validate_command_security(["dnf", "group"])


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_configure_autofs_validates_remotely_via_execute_safe(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.validator import ValidationEngine
    from tasks.network_storage import ConfigureAutofsTask

    # Direct map case
    direct_task = ConfigureAutofsTask()
    direct_task.generate(
        server="10.10.30.18",
        export="/exports/rhcsa/data",
        mount="/mnt/autodata",
        map="auto.data",
        map_type="direct",
    )
    direct_task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")
    mock_lab_run.side_effect = [
        (0, "active"),                                            # is-active autofs
        (0, "enabled"),                                           # is-enabled autofs
        (0, "/- /etc/auto.data\n"),                               # cat /etc/auto.master
        (0, "/mnt/autodata -rw 10.10.30.18:/exports/rhcsa/data"), # cat /etc/auto.data
        (0, "MANIFEST.txt"),
        (0, "10.10.30.18:/exports/rhcsa/data nfs4 rw,relatime"),
    ]
    direct_res = ValidationEngine().validate_task(direct_task)
    by_name = {c.name: c for c in direct_res.checks}
    assert by_name["master_entry"].passed is True
    assert by_name["master_entry"].points == 5
    assert by_name["map_file"].passed is True
    assert by_name["map_file"].points == 4

    # Indirect map case with missing map file
    indirect_task = ConfigureAutofsTask()
    indirect_task.generate(
        server="10.10.30.18",
        export="/exports/rhcsa/shared",
        mount="/mnt/shared",
        map="auto.shared",
        map_type="indirect",
    )
    indirect_task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")
    mock_lab_run.side_effect = [
        (0, "active"),
        (0, "enabled"),
        (0, "/mnt/shared /etc/auto.shared\n"),
        (1, "No such file or directory"),
    ]
    indirect_res = ValidationEngine().validate_task(indirect_task)
    by_name_ind = {c.name: c for c in indirect_res.checks}
    assert by_name_ind["master_entry"].passed is False
    assert by_name_ind["master_entry"].points == 2
    assert by_name_ind["map_file"].passed is False
    assert by_name_ind["map_file"].points == 0

    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_autofs_home_validates_remotely_via_execute_safe(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.validator import ValidationEngine
    from tasks.network_storage import AutofsHomeDirectoriesTask

    # Valid case
    task = AutofsHomeDirectoriesTask()
    task.generate(
        server="10.10.30.18",
        export="/exports/rhcsa/guests",
    )
    task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")
    mock_lab_run.side_effect = [
        (0, "active"),
        (0, "enabled"),
        (0, "/home/guests /etc/auto.home\n"),
        (0, "* -rw,sync 10.10.30.18:/exports/rhcsa/guests/&\n"),
        (0, "README.txt"),
        (0, "10.10.30.18:/exports/rhcsa/guests/user1 nfs4 rw,relatime"),
    ]
    res = ValidationEngine().validate_task(task)
    by_name = {c.name: c for c in res.checks}
    assert by_name["master_home"].passed is True
    assert by_name["master_home"].points == 6
    assert by_name["wildcard_map"].passed is True
    assert by_name["wildcard_map"].points == 8
    assert res.score == 18

    # Missing/invalid config case
    mock_lab_run.side_effect = [
        (0, "active"),
        (0, "enabled"),
        (0, "# /home/guests /etc/auto.home\n"),
        (1, "No such file or directory"),
    ]
    fail_res = ValidationEngine().validate_task(task)
    fail_by_name = {c.name: c for c in fail_res.checks}
    assert fail_by_name["master_home"].passed is False
    assert fail_by_name["master_home"].points == 0
    assert fail_by_name["wildcard_map"].passed is False
    assert fail_by_name["wildcard_map"].points == 0

    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


def _disk_probe(script, disk_names, *, authorized=None, partitioned=()):
    import json, shlex
    args = shlex.split(script)
    names = disk_names if authorized is None else authorized
    if args[:2] == ["cat", "/var/lib/rhcsa-simulator/practice_devices.conf"]:
        return 0, json.dumps({"mode": "real", "devices": ["/dev/disk/by-id/lab-" + d for d in names]})
    if args[0] == "readlink":
        return 0, "/dev/" + args[-1].split("lab-")[-1]
    if args[0] == "lsblk" and "--json" in args:
        device = args[-1]
        return 0, json.dumps({"blockdevices": [{"name": device, "type": "disk",
            "size": 1024**3, "mountpoint": None, "fstype": None, "pttype": None,
            "ro": False, "children": [{"name": device + "1"}] if device[5:] in partitioned else []}]})
    if args[0] == "wipefs" and "--no-act" in args:
        return 0, ""
    return None


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_extend_filesystem_inject_and_validate_route_remotely(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.execution_target import use_execution_target
    from core.validator import ValidationEngine
    from tasks.filesystems import ExtendFilesystemTask

    task = ExtendFilesystemTask()
    task.pv_dev = None
    task.vg_name = "vg_practice"
    task.lv_name = "lv_practice"
    task.device = "/dev/vg_practice/lv_practice"
    task.mount_point = "/mnt/practice_extend"
    task.fstype = "ext4"
    task.expected_size_mb = 200
    target = lab_target("10.10.30.17", name="vm2")
    task.set_execution_target(target, vm_id="vm2")

    # resolve_target_resources + inject_fault must probe remote disks, skip
    # /dev/sda (has partitions), pick unused /dev/sdb, and call mkdir -p remotely
    def _fake_inject_run(script, host=None, user=None, timeout=120):
        return _disk_probe(script, ["sda", "sdb"], partitioned=["sda"]) or (0, "")

    mock_lab_run.side_effect = _fake_inject_run
    with patch("tasks.troubleshooting.save_fault_state"), \
         use_execution_target(target):
        task.resolve_target_resources()
        ok, _msg = task.inject_fault()
    assert ok is True
    assert task.pv_dev == "/dev/sdb"
    scripts = [c.args[0] for c in mock_lab_run.call_args_list]
    assert any("'pvcreate' '-ff' '-y' '/dev/sdb'" in s for s in scripts)
    assert not any("'/dev/sda'" in s and "pvcreate" in s for s in scripts)
    assert any("'mkdir' '-p' '/mnt/practice_extend'" in s for s in scripts)

    # validate must read fstype (blkid), mount point (findmnt), and size (df -Pm) remotely
    mock_lab_run.reset_mock()
    mock_lab_run.side_effect = [
        (0, "ext4\n"),
        (0, "/mnt/practice_extend\n"),
        (
            0,
            "Filesystem 1048576-blocks Used Available Capacity Mounted on\n"
            "/dev/mapper/vg_practice-lv_practice 200 10 190 5% /mnt/practice_extend\n",
        ),
    ]
    result = ValidationEngine().validate_task(task)
    by_name = {c.name: c for c in result.checks}
    assert by_name["filesystem_type"].passed is True
    assert by_name["filesystem_size"].passed is True
    assert result.passed is True
    assert result.score == 10

    called = [c.args[0] for c in mock_lab_run.call_args_list]
    assert any("'blkid'" in s for s in called)
    assert any("'findmnt'" in s for s in called)
    assert any("'df' '-Pm'" in s for s in called)

    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_get_free_practice_disk_works_for_nvme_and_skips_os_disk(
    mock_lab_run,
    mock_local_run,
):
    from core.execution_target import get_free_practice_disks, use_execution_target

    def _fake_run(script, host=None, user=None, timeout=120):
        return _disk_probe(script, ["nvme0n1", "nvme0n2", "vdb"], partitioned=["nvme0n1"]) or (0, "")

    mock_lab_run.side_effect = _fake_run
    target = lab_target("10.10.30.17", name="vm2")
    with use_execution_target(target):
        disks = get_free_practice_disks(count=2)

    assert disks == ["/dev/nvme0n2", "/dev/vdb"]
    mock_local_run.assert_not_called()


@patch("core.lab_machine.run")
def test_lvm_and_swap_resolve_target_resources_on_remote_vm(mock_lab_run):
    from core.execution_target import use_execution_target
    from tasks.lvm import CreatePVTask, ExtendVGTask
    from tasks.swap import CreateSwapPartitionTask

    def _fake_run(script, host=None, user=None, timeout=120):
        return _disk_probe(script, ["sda", "nvme0n2", "nvme0n3"], partitioned=["sda"]) or (0, "")

    mock_lab_run.side_effect = _fake_run
    target = lab_target("10.10.30.17", name="vm2")

    pv_task = CreatePVTask()
    pv_task.set_execution_target(target, vm_id="vm2")
    ext_vg = ExtendVGTask()
    ext_vg.set_execution_target(target, vm_id="vm2")
    swap_task = CreateSwapPartitionTask()
    swap_task.generate(size_mb=256)
    swap_task.set_execution_target(target, vm_id="vm2")

    with use_execution_target(target):
        pv_task.resolve_target_resources()
        ext_vg.resolve_target_resources()
        swap_task.resolve_target_resources()

    assert pv_task.device == "/dev/nvme0n2"
    assert "/dev/nvme0n2" in pv_task.description
    assert ext_vg.base_device == "/dev/nvme0n2"
    assert ext_vg.new_device == "/dev/nvme0n3"
    assert "/dev/nvme0n3" in ext_vg.description
    assert swap_task.loop_device == "/dev/nvme0n2"
    assert swap_task.device == "/dev/nvme0n2p1"


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_secure_sshd_validates_effective_config_remotely(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.validator import ValidationEngine
    from tasks.ssh import SecureSSHDTask

    task = SecureSSHDTask()
    task.disable_root = True
    task.disable_password = True
    task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")

    # Effective config with both disabled
    mock_lab_run.side_effect = [
        (0, "port 22\npermitrootlogin no\npasswordauthentication no\n"),
        (0, "active"),
    ]
    res = ValidationEngine().validate_task(task)
    by_name = {c.name: c for c in res.checks}
    assert by_name["root_disabled"].passed is True
    assert by_name["root_disabled"].points == 6
    assert by_name["password_disabled"].passed is True
    assert by_name["password_disabled"].points == 4
    assert res.passed is True
    assert res.score == 12

    # Effective config with both enabled
    mock_lab_run.side_effect = [
        (0, "permitrootlogin yes\npasswordauthentication yes\n"),
        (0, "active"),
    ]
    fail_res = ValidationEngine().validate_task(task)
    fail_by_name = {c.name: c for c in fail_res.checks}
    assert fail_by_name["root_disabled"].passed is False
    assert fail_by_name["password_disabled"].passed is False

    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()


@patch("validators.safe_executor.subprocess.run")
@patch("core.execution_target.subprocess.run")
@patch("core.lab_machine.run")
def test_scp_from_remote_validates_destination_remotely(
    mock_lab_run,
    mock_target_local_run,
    mock_executor_local_run,
):
    from core.validator import ValidationEngine
    from tasks.ssh import SCPFromRemoteTask

    task = SCPFromRemoteTask().generate(remote_src="/etc/hostname", local_dest="/tmp/retrieved_file.txt")
    task.set_execution_target(lab_target("10.10.30.17", name="vm2"), vm_id="vm2")

    # Remote file exists and is non-empty
    mock_lab_run.return_value = (0, "")
    res = ValidationEngine().validate_task(task)
    by_name = {c.name: c for c in res.checks}
    assert by_name["file_retrieved"].passed is True
    assert by_name["file_retrieved"].points == 6
    assert by_name["file_valid"].passed is True
    assert by_name["file_valid"].points == 4
    assert res.passed is True
    assert res.score == 10
    import shlex
    commands = [shlex.split(call.args[0]) for call in mock_lab_run.call_args_list]
    assert commands == [["test", "-f", "/tmp/retrieved_file.txt"], ["test", "-s", "/tmp/retrieved_file.txt"],
                        ["cmp", "-s", "--", "/etc/hostname", "/tmp/retrieved_file.txt"]]

    # Remote file is missing or empty
    mock_lab_run.return_value = (1, "")
    fail_res = ValidationEngine().validate_task(task)
    fail_by_name = {c.name: c for c in fail_res.checks}
    assert fail_by_name["file_retrieved"].passed is False
    assert fail_by_name["file_valid"].passed is False
    assert fail_res.passed is False
    assert fail_res.score == 0

    mock_target_local_run.assert_not_called()
    mock_executor_local_run.assert_not_called()
