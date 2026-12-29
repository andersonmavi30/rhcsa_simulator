"""Subprocess-level 3-VM emulation.

The fake ssh executable implements a tiny stateful lab. Production code uses
its normal subprocess, SSH quoting, ExecutionTarget, task lifecycle, recovery
record and grading paths. No host block device or network service is changed.
"""
import json
import sys
from pathlib import Path

from core import task_env
from core.execution_target import lab_target
from core.validator import ValidationEngine
from core.vm_reboot import VMRebootController
from core.reboot_engine import RebootEngine
from core.session_context import SessionContext
from tasks.lvm import LVMFullWorkflowTask
from tasks.network_storage import PersistentNFSMountTask, ConfigureAutofsTask


SSH_EMULATOR = r'''
import json, os, shlex, sys
from pathlib import Path
p = Path(os.environ["RHCSA_EMULATED_LAB"])
state = json.loads(p.read_text())
host = sys.argv[-2].split("@")[-1]
assert host in ("vm2", "vm3"), host
script = sys.stdin.read()
state["calls"].append([host, script])
machine = state[host]
def finish(out="", rc=0):
    p.write_text(json.dumps(state))
    if out:
        print(out, end="")
    sys.exit(rc)
if "printf 'HOSTNAME=" in script:
    finish("HOSTNAME=" + host + "\nMACHINE_ID=identity-" + host +
           "\nBOOT_ID=" + machine["boot"] + "\nSYSTEM_STATE=running\n")
if script.startswith("if test -e"):
    # Network storage preflight checks absence of a candidate map.
    path = shlex.split(script)[3].rstrip(";")
    finish(machine["files"].get(path, "__ABSENT__"))
args = shlex.split(script)
cmd = args[0]
files = machine["files"]
disk = machine["disk"]
dev = "/dev/nvme0n2"
lv = "/dev/mapper/vg_lab-lv_lab"
mp = "/mnt/lab"
if cmd == "true":
    finish()
if cmd == "cat":
    finish(files[args[1]]) if args[1] in files else finish(rc=1)
if cmd == "readlink":
    finish(lv if args[-1] == lv else dev)
if cmd == "lsblk":
    if "--json" in args:
        if "MOUNTPOINTS" in " ".join(args):
            diskrow = {"name": dev, "type": "disk", "uuid": None, "mountpoints": [None]}
            if disk["lv"]:
                diskrow["children"] = [{"name": lv, "type": "lvm", "uuid": "uuid-lab",
                                        "mountpoints": [mp if machine["mounted"] else None]}]
            finish(json.dumps({"blockdevices": [diskrow]}))
        finish(json.dumps({"blockdevices": [{"name": dev, "type": "disk",
            "size": 1024**3, "mountpoint": None, "fstype": "LVM2_member" if disk["pv"] else None,
            "pttype": None, "ro": False}]}))
    finish(disk["fs"]) if disk["fs"] else finish(rc=1)
if cmd == "wipefs":
    if "--no-act" in args:
        finish("LVM2_member" if disk["pv"] else "")
    assert args[-1] == dev
    disk.update(pv=False, vg=False, lv=False, fs="")
    finish()
if cmd == "pvs":
    if "--separator" in args:
        finish(dev + "|vg_lab\n" if disk["vg"] else "")
    if not disk["pv"]:
        finish(rc=1)
    finish("vg_lab" if disk["vg"] else "")
if cmd == "lvs":
    finish("400") if disk["lv"] else finish(rc=1)
if cmd == "blkid":
    finish("uuid-lab") if disk["fs"] else finish(rc=1)
if cmd == "pvcreate":
    assert args[-1] == dev
    disk["pv"] = True
    finish()
if cmd == "vgcreate":
    assert args[-1] == dev and disk["pv"]
    disk["vg"] = True
    finish()
if cmd == "lvcreate":
    assert disk["vg"]
    disk["lv"] = True
    finish()
if cmd == "mkfs.xfs":
    assert disk["lv"]
    disk["fs"] = "xfs"
    finish()
if cmd == "mount":
    if "-t" in args:
        machine["nfs"][args[-1]] = args[-2]
    else:
        assert disk["fs"] and args[-1] == mp
        machine["mounted"] = True
    finish()
if cmd == "umount":
    if args[-1] == mp:
        machine["mounted"] = False
    else:
        machine["nfs"].pop(args[-1], None)
    finish()
if cmd == "findmnt":
    if "--verify" in args:
        finish()
    if "-M" in args:
        point = args[args.index("-M") + 1]
        if point == mp and machine["mounted"]:
            finish("uuid-lab xfs")
        if point in machine["nfs"]:
            finish(machine["nfs"][point] + " nfs4 rw")
        finish(rc=1)
    rows = ([mp + " " + lv + " xfs"] if machine["mounted"] else [])
    rows += [point + " " + source + " nfs4" for point, source in machine["nfs"].items()]
    finish("\n".join(rows))
if cmd == "systemctl":
    if args[1] == "reboot":
        machine["boot"] = "changed"
        machine["mounted"] = "UUID=uuid-lab /mnt/lab" in files["/etc/fstab"]
        machine["nfs"] = {}
        for line in files["/etc/fstab"].splitlines():
            fields = line.split()
            if len(fields) >= 4 and fields[2] == "nfs":
                machine["nfs"][fields[1]] = fields[0]
    if args[1] in ("is-active", "is-enabled"):
        finish("active" if args[1] == "is-active" else "enabled")
    finish()
if cmd == "python3":
    # The cleanup compare-and-write command. Never execute arbitrary code.
    if args[-3] == "/etc/fstab":
        assert files["/etc/fstab"] == args[-2]
        files["/etc/fstab"] = args[-1]
    elif args[-3].startswith("/etc/auto."):
        assert files[args[-3]] == args[-2]
        files[args[-3]] = args[-1]
    else:
        assert files["/etc/fstab"] == args[-2]
        files["/etc/fstab"] = args[-1]
    finish()
if cmd == "vgremove":
    disk.update(vg=False, lv=False, fs="")
    finish()
if cmd == "pvremove":
    disk["pv"] = False
    finish()
if cmd in ("partprobe", "test"):
    finish()
if cmd == "rm":
    files.pop(args[-1], None)
    finish()
if cmd == "ls":
    point = args[-1]
    if point == "/home/guests/user1" and "* -rw,sync vm3:/exports/rhcsa/guests/&" in files.get("/etc/auto.home", ""):
        machine["nfs"][point] = "vm3:/exports/rhcsa/guests/user1"
        finish("README.txt")
    if point == "/shares/docs" and "* -rw vm3:/exports/rhcsa/shared/&" in files.get("/etc/auto.shares", ""):
        machine["nfs"][point] = "vm3:/exports/rhcsa/shared/docs"
        finish("index.txt")
    finish(rc=1)
finish("Unimplemented fake command: " + str(args), rc=127)
'''


def _setup(tmp_path, monkeypatch):
    state_path = tmp_path / "lab.json"
    base = {"boot": "old", "mounted": False, "nfs": {},
            "disk": {"pv": False, "vg": False, "lv": False, "fs": ""},
            "files": {"/etc/fstab": "UUID=root / xfs defaults 0 0\n",
                      "/etc/auto.master": "# original\n",
                      "/var/lib/rhcsa-simulator/practice_devices.conf":
                          json.dumps({"mode": "real", "devices": ["/dev/disk/by-id/practice"]})}}
    state_path.write_text(json.dumps({"vm2": base, "vm3": base, "calls": []}))
    bin_path = tmp_path / "bin"
    bin_path.mkdir()
    ssh = bin_path / "ssh"
    ssh.write_text("#!" + sys.executable + "\n" + SSH_EMULATOR)
    ssh.chmod(0o700)
    import os
    monkeypatch.setenv("PATH", str(bin_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("RHCSA_EMULATED_LAB", str(state_path))
    monkeypatch.setattr("core.lab_machine.load_config", lambda: {"host": "vm2", "user": "root"})
    monkeypatch.setattr("core.nfs_server.load_config", lambda: {"host": "vm3", "exports": ["/exports/rhcsa/shared"]})
    monkeypatch.setattr("tasks.troubleshooting.FAULT_STATE_FILE", str(tmp_path / "faults.json"))
    return state_path


def _edit_state(path, filename, text):
    state = json.loads(path.read_text())
    state["vm2"]["files"][filename] = text
    path.write_text(json.dumps(state))


def _reboot(task, runtime, context, monkeypatch):
    controller = VMRebootController(connect_timeout=2, boot_timeout=5, retry_interval=0, max_retries=3)
    monkeypatch.setattr(controller, "_reject_local_host", lambda host: None)
    monkeypatch.setattr(context, "save_recovery_checkpoint", lambda: "/tmp/emulated-checkpoint")
    ready = controller.reboot_verified_vm({"host": "vm2", "user": "root"}, context)
    assert ready["success"] and ready["boot_id"] == "changed"
    return RebootEngine().validate_post_reboot(task, runtime, vm_ready=True)


def test_lvm_subprocess_lifecycle_reboot_and_cleanup(tmp_path, monkeypatch):
    path = _setup(tmp_path, monkeypatch)
    task = LVMFullWorkflowTask().generate(device="/dev/loop1", vg_name="vg_lab", lv_name="lv_lab",
                                          size=400, fstype="xfs", mount="/mnt/lab")
    assert not task_env.setup_task(task, verbose=False).get("unavailable")
    assert task.vm_id == "vm2" and task.device == "/dev/nvme0n2"
    target = task.execution_target
    for command in [
        ["pvcreate", task.device], ["vgcreate", "vg_lab", task.device],
        ["lvcreate", "-L", "400M", "-n", "lv_lab", "vg_lab"],
        ["mkfs.xfs", "/dev/vg_lab/lv_lab"], ["mount", "/dev/vg_lab/lv_lab", "/mnt/lab"]]:
        assert target.run(command).success
    _edit_state(path, "/etc/fstab", "UUID=root / xfs defaults 0 0\nUUID=uuid-lab /mnt/lab xfs defaults 0 0\n")
    runtime = ValidationEngine().validate_task(task)
    assert runtime.passed and runtime.score == 20
    assert _reboot(task, runtime, SessionContext(mode="practice"), monkeypatch).passed
    assert task_env.reset_after_task(task)
    state = json.loads(path.read_text())
    assert not state["vm2"]["disk"]["pv"] and not state["vm2"]["mounted"]
    assert state["vm2"]["files"]["/etc/fstab"] == "UUID=root / xfs defaults 0 0\n"
    assert state["vm3"]["boot"] == "old"
    assert all(host == "vm2" for host, _ in state["calls"])


def test_nfs_subprocess_client_persistence_and_cleanup(tmp_path, monkeypatch):
    path = _setup(tmp_path, monkeypatch)
    task = PersistentNFSMountTask().generate(server="vm3", export="/exports/rhcsa/shared", mount_point="/mnt/shared")
    assert not task_env.setup_task(task, verbose=False).get("unavailable")
    assert task.execution_target.host == "vm2" and task.nfs_server == "vm3"
    assert task.execution_target.run(["mount", "-t", "nfs", "vm3:/exports/rhcsa/shared", "/mnt/shared"]).success
    _edit_state(path, "/etc/fstab", "UUID=root / xfs defaults 0 0\nvm3:/exports/rhcsa/shared /mnt/shared nfs defaults,_netdev 0 0\n")
    runtime = ValidationEngine().validate_task(task)
    assert runtime.passed
    assert _reboot(task, runtime, SessionContext(mode="practice"), monkeypatch).passed
    from core.remote_network_storage import cleanup_task
    assert cleanup_task(task)[0]
    state = json.loads(path.read_text())
    assert not state["vm2"]["nfs"]
    assert state["vm3"]["boot"] == "old"
    assert all(host == "vm2" for host, _ in state["calls"])


def test_autofs_subprocess_triggers_child_not_parent(tmp_path, monkeypatch):
    path = _setup(tmp_path, monkeypatch)
    task = ConfigureAutofsTask().generate(server="vm3", export="/exports/rhcsa/shared", mount="/shares",
                                          map="auto.shares", map_type="indirect")
    assert not task_env.setup_task(task, verbose=False).get("unavailable")
    _edit_state(path, "/etc/auto.master", "# original\n/shares /etc/auto.shares\n")
    _edit_state(path, "/etc/auto.shares", "* -rw vm3:/exports/rhcsa/shared/&\n")
    runtime = ValidationEngine().validate_task(task)
    assert runtime.passed
    state = json.loads(path.read_text())
    assert state["vm2"]["nfs"] == {"/shares/docs": "vm3:/exports/rhcsa/shared/docs"}
    from core.remote_network_storage import cleanup_task
    assert cleanup_task(task)[0]
    state = json.loads(path.read_text())
    assert state["vm2"]["files"]["/etc/auto.master"] == "# original\n"
    assert "/etc/auto.shares" not in state["vm2"]["files"]
    assert not state["vm2"]["nfs"]

def test_autofs_home_recovers_abandoned_exact_practice_map(tmp_path, monkeypatch):
    from tasks.network_storage import AutofsHomeDirectoriesTask
    from core.remote_network_storage import cleanup_task
    path = _setup(tmp_path, monkeypatch)
    task = AutofsHomeDirectoriesTask().generate(server="vm3", export="/exports/rhcsa/guests")
    _edit_state(path, "/etc/auto.home", "* -rw,sync vm3:/exports/rhcsa/guests/&\n")
    _edit_state(path, "/etc/auto.master", "# original\n/home/guests /etc/auto.home\n")
    assert not task_env.setup_task(task, verbose=False).get("unavailable")
    state = json.loads(path.read_text())
    assert "/etc/auto.home" not in state["vm2"]["files"]
    assert state["vm2"]["files"]["/etc/auto.master"] == "# original\n"
    assert cleanup_task(task)[0]
    assert state["vm3"] == json.loads(path.read_text())["vm3"]


def test_autofs_home_preserves_empty_stock_map(tmp_path, monkeypatch):
    from tasks.network_storage import AutofsHomeDirectoriesTask
    from core.remote_network_storage import cleanup_task
    path = _setup(tmp_path, monkeypatch)
    baseline = "# Distribution map\n"
    _edit_state(path, "/etc/auto.home", baseline)
    task = AutofsHomeDirectoriesTask().generate(server="vm3", export="/exports/rhcsa/guests")
    assert not task_env.setup_task(task, verbose=False).get("unavailable")
    _edit_state(path, "/etc/auto.home", "* -rw,sync vm3:/exports/rhcsa/guests/&\n")
    _edit_state(path, "/etc/auto.master", "# original\n/home/guests /etc/auto.home\n")
    result = ValidationEngine().validate_task(task)
    assert result.passed and result.score == task.points
    assert cleanup_task(task)[0]
    state = json.loads(path.read_text())
    assert not state["vm2"]["nfs"]
    assert state["vm2"]["files"]["/etc/auto.home"] == baseline
    assert state["vm2"]["files"]["/etc/auto.master"] == "# original\n"


def test_autofs_home_preserves_foreign_map(tmp_path, monkeypatch):
    from tasks.network_storage import AutofsHomeDirectoriesTask
    path = _setup(tmp_path, monkeypatch)
    original = "* -rw other:/homes/&\n"
    _edit_state(path, "/etc/auto.home", original)
    task = AutofsHomeDirectoriesTask().generate(server="vm3", export="/exports/rhcsa/guests")
    assert task_env.setup_task(task, verbose=False).get("unavailable")
    state = json.loads(path.read_text())
    assert state["vm2"]["files"]["/etc/auto.home"] == original
    assert all("rm" not in script.split()[:1] for _, script in state["calls"])
