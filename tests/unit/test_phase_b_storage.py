"""Phase B regressions: isolated fake VM2/VM3, never write a real disk."""
import json
import shlex
from unittest.mock import patch

import pytest

from core import execution_target as et, task_env
from core.validator import ValidationEngine
from tasks.lvm import LVMFullWorkflowTask
from tasks.network_storage import MountNFSShareTask, PersistentNFSMountTask, ConfigureAutofsTask
from validators.safe_executor import ExecutionResult


def result(out="", rc=0):
    return ExecutionResult(returncode=rc, stdout=out, stderr="", success=rc == 0)


class DiskVM:
    def __init__(self):
        self.authorized = ["os", "signed", "good", "second"]
        self.devices = {"os": "/dev/vda", "signed": "/dev/vdb",
                        "good": "/dev/nvme0n2", "second": "/dev/vdc"}
        self.calls = []

    def run(self, script, host=None, user=None, timeout=None):
        assert host == "vm2"
        args = shlex.split(script)
        self.calls.append(args)
        if args[0] == "cat":
            return 0, json.dumps({"mode": "real", "devices": ["/dev/disk/by-id/" + s for s in self.authorized]})
        if args[0] == "readlink":
            return 0, self.devices[args[-1].split("/")[-1]]
        if args[0] == "lsblk":
            dev = args[-1]
            return 0, json.dumps({"blockdevices": [{
                "name": dev, "type": "disk", "size": 1024**3, "mountpoint": None,
                "fstype": "ext4" if dev == "/dev/vdb" else None, "pttype": None,
                "ro": False, "children": [{"name": "/dev/vda1"}] if dev == "/dev/vda" else [],
            }]})
        if args[0] == "wipefs":
            assert "--no-act" in args
            return 0, ""
        raise AssertionError(args)


def test_explicit_blank_pool_skips_os_signed_and_unlisted_disk():
    fake = DiskVM()
    fake.authorized.remove("second")
    target = et.lab_target("vm2")
    with patch("core.lab_machine.run", side_effect=fake.run), et.use_execution_target(target):
        assert et.get_free_practice_disks(count=None) == ["/dev/nvme0n2"]
        assert et.verify_allocated_disk("/dev/nvme0n2", blank=True)
        fake.devices["good"] = "/dev/vdd"
        assert not et.verify_allocated_disk("/dev/nvme0n2")
    assert not any("/dev/vdc" in c for c in fake.calls)


def test_missing_remote_pool_fails_closed_and_never_calls_local():
    target = et.lab_target("vm2")
    with patch("core.lab_machine.run", return_value=(255, "unreachable")), \
         patch("core.execution_target.subprocess.run") as local, et.use_execution_target(target):
        assert et.get_free_practice_disk() is None
        local.assert_not_called()


def test_remote_pool_reservations_are_distinct():
    fake = DiskVM()
    target = et.lab_target("vm2")
    with patch("core.lab_machine.run", side_effect=fake.run), et.use_execution_target(target):
        first = et.get_free_practice_disk()
        target.reserved_disks.add(first)
        second = et.get_free_practice_disk()
    assert (first, second) == ("/dev/nvme0n2", "/dev/vdc")


def test_all_storage_classes_bind_remote_disk_before_showing_device(initialized_registry):
    from tasks.registry import TaskRegistry
    fake = DiskVM()
    for category in ("lvm", "filesystems", "partitioning", "swap"):
        for cls in TaskRegistry.get_tasks_by_category(category):
            task = cls()
            if not task.disk_slots:
                continue
            with patch("core.lab_machine.run", side_effect=fake.run):
                task.generate()
                target = et.lab_target("vm2")
                task.set_execution_target(target, "vm2")
                with et.use_execution_target(target):
                    task.resolve_target_resources()
            assert "/dev/loop" not in task.description
            assert all("/dev/loop" not in hint for hint in task.hints)
            assert len(target.disk_identities) == task.disk_slots, task.id


def test_resource_failure_does_not_inject_or_grade_or_cleanup():
    task = LVMFullWorkflowTask().generate(device="/dev/loop1")
    target = et.lab_target("vm2")
    task.has_fault_injection = True
    with patch("core.execution_target.target_for_task", return_value=(target, "vm2")), \
         patch("core.lab_machine.run", return_value=(255, "no route")), \
         patch.object(task, "inject_fault", create=True) as inject, patch.object(task, "validate") as validate:
        state = task_env.setup_task(task, verbose=False)
        assert state["unavailable"]
        assert "Task unavailable" in task.description
        assert not ValidationEngine().validate_task(task).passed
        inject.assert_not_called()
        validate.assert_not_called()


def _workflow(correct_vg=True, correct_size=True, correct_mount=True, correct_fstab=True):
    task = LVMFullWorkflowTask().generate(device="/dev/nvme0n2", vg_name="vg_lab", lv_name="lv_lab",
                                          size=400, fstype="xfs", mount="/mnt/lab")
    task.set_execution_target(et.lab_target("vm2"), "vm2")
    def fake(script, host=None, **kwargs):
        assert host == "vm2"
        args = shlex.split(script)
        if args[0] == "pvs":
            return 0, ("vg_lab" if correct_vg else "wrong") if "-o" in args else "PV"
        if args[0] == "lvs":
            return 0, "400" if correct_size else "100"
        if args[0] == "lsblk":
            return 0, "xfs"
        if args[0] == "blkid":
            return 0, "uuid-lab"
        if args[0] == "findmnt":
            return 0, ("uuid-lab" if correct_mount else "other") + " xfs"
        if args[0] == "cat":
            return 0, "UUID=" + ("uuid-lab" if correct_fstab else "wrong") + " /mnt/lab xfs defaults 0 0\n"
        raise AssertionError(args)
    with patch("core.lab_machine.run", side_effect=fake), patch("core.execution_target.subprocess.run") as local:
        validation = ValidationEngine().validate_task(task)
        local.assert_not_called()
        return validation


@pytest.mark.parametrize("wrong", ["correct_vg", "correct_size", "correct_mount", "correct_fstab"])
def test_lvm_workflow_rejects_each_missing_requirement(wrong):
    res = _workflow(**{wrong: False})
    assert not res.passed
    assert 0 < res.score < 20


def test_lvm_workflow_full_score():
    assert _workflow().passed and _workflow().score == 20


@pytest.mark.parametrize("cls", [MountNFSShareTask, PersistentNFSMountTask, ConfigureAutofsTask])
def test_nfs_client_targets_vm2_with_vm3_config(cls):
    with patch("core.lab_machine.load_config", return_value={"host": "vm2"}), \
         patch("core.nfs_server.load_config", return_value={"host": "vm3", "exports": ["/export"]}):
        task = cls().generate()
        target, vm = et.target_for_task(task)
        assert (vm, target.host, task.nfs_server) == ("vm2", "vm2", "vm3")


def test_persistent_nfs_rejects_different_server_even_at_same_path():
    task = PersistentNFSMountTask().generate(server="vm3", export="/export", mount_point="/mnt/shared")
    task.set_execution_target(et.lab_target("vm2"), "vm2")
    def fake(script, host=None, **kwargs):
        assert host == "vm2"
        args = shlex.split(script)
        if args[0] == "test":
            return 0, ""
        if args[0] == "cat":
            return 0, "vm3:/export /mnt/shared nfs defaults,_netdev 0 0"
        if args[0] == "findmnt":
            return 0, "other:/export nfs4 rw"
        raise AssertionError(args)
    with patch("core.lab_machine.run", side_effect=fake):
        assert not ValidationEngine().validate_task(task).passed


def test_remote_cleanup_refuses_changed_identity_and_no_writes():
    from core.remote_storage import cleanup_record
    fake = DiskVM()
    fake.devices["good"] = "/dev/vdd"
    info = {"host": "vm2", "user": "root", "vm_id": "vm2",
            "disks": {"/dev/nvme0n2": "/dev/disk/by-id/good"}, "mount": "/mnt/lab", "vg": "vg_lab"}
    with patch("core.lab_machine.load_config", return_value={"host": "vm2"}), \
         patch("core.lab_machine.run", side_effect=fake.run):
        ok, _ = cleanup_record(info)
    assert not ok
    assert all(c[0] in ("cat", "readlink") for c in fake.calls)
