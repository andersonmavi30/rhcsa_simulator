"""Conservative cleanup for explicitly allocated disposable remote disks.

Never discovers a new cleanup target. The recorded host and stable disk
identities must still match the authorized pool. Unexpected mounts or shared
VGs require manual review rather than a broad wipe.
"""
import json

from core import execution_target

SUFFIX = "__remote_storage"


def record_allocation(task):
    target = task.execution_target
    if not target.is_remote or not target.disk_identities:
        return
    from tasks.troubleshooting import save_fault_state, load_fault_state
    if load_fault_state(task.id + SUFFIX):
        raise RuntimeError("Previous allocation still requires cleanup; refusing to overwrite it")
    mount = getattr(task, "mount_point", None) or task.params.get("mount_point")
    save_fault_state(task.id + SUFFIX, {
        "restore_type": "remote_storage",
        "host": target.host, "user": target.user,
        "vm_id": target.name, "disks": dict(target.disk_identities),
        "mount": mount, "vg": getattr(task, "vg_name", None),
        "task_id": task.id,
    })


def cleanup_task(task):
    from tasks.troubleshooting import load_fault_state, clear_fault_state
    state = load_fault_state(task.id + SUFFIX)
    if not state:
        return False, "No recorded remote storage allocation"
    ok, msg = cleanup_record(state["restore_info"])
    if ok:
        clear_fault_state(task.id + SUFFIX)
        clear_fault_state(task.id)
    return ok, msg


def cleanup_record(info):
    from core import lab_machine
    cfg = lab_machine.load_config() or {}
    if (cfg.get("host"), cfg.get("user", "root")) != (info.get("host"), info.get("user")):
        return False, "VM2 registration changed; remote storage cleanup refused"
    if info.get("swap_file"):
        return _cleanup_swap_file(execution_target.lab_target(info["host"], info["user"]), info)
    disks = info.get("disks", {})
    if not isinstance(disks, dict) or not disks:
        return False, "No recorded disk identity"
    target = execution_target.lab_target(info["host"], info["user"], name=info["vm_id"])
    target.disk_identities.update(disks)
    with execution_target.use_execution_target(target):
        try:
            return _cleanup(target, info)
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            return False, f"Remote cleanup stopped: {exc}"


def _cleanup(target, info):
    disks = list(info["disks"])
    mount = info.get("mount")
    vg = info.get("vg")
    nodes = {}
    def run(command):
        result = target.run(command, timeout=30)
        if not result.success:
            raise RuntimeError(f"{command[0]} failed")
        return result.stdout

    def guard():
        if not all(execution_target.verify_allocated_disk(disk) for disk in disks):
            raise RuntimeError("disk identity or authorization changed")

    def collect(node):
        name = node["name"]
        if node["type"] not in ("disk", "part", "lvm"):
            raise RuntimeError(f"unexpected device type on {name}")
        points = node["mountpoints"]
        if not isinstance(points, list):
            raise RuntimeError("invalid mount information")
        for point in filter(None, points):
            if point != "[SWAP]" and (not mount or point != mount):
                raise RuntimeError(f"unexpected mount on {name}: {point}")
        if name in nodes:
            return
        nodes[name] = node
        for child in node.get("children", []):
            collect(child)

    guard()
    for disk in disks:
        data = json.loads(run(["lsblk", "--json", "--paths", "--output",
                               "NAME,TYPE,UUID,MOUNTPOINTS", disk]))
        roots = data["blockdevices"]
        if len(roots) != 1 or roots[0]["name"] != disk or roots[0]["type"] != "disk":
            raise RuntimeError("disk topology changed")
        collect(roots[0])

    # Confirm a VG has no PV outside these allocated disks before removal.
    pvs = run(["pvs", "--noheadings", "--separator", "|", "-o", "pv_name,vg_name"])
    local_pvs = []
    for line in pvs.splitlines():
        fields = [part.strip() for part in line.split("|")]
        if len(fields) != 2:
            raise RuntimeError("invalid PV report")
        device, group = fields
        if device in nodes:
            if group and group != vg:
                raise RuntimeError("unexpected VG on practice disk")
            local_pvs.append((device, group))
        elif vg and group == vg:
            raise RuntimeError("VG spans a disk outside the allocation")
    if any(n["type"] == "lvm" for n in nodes.values()) and not any(g for _, g in local_pvs):
        raise RuntimeError("unverified LVM descendants")

    # Remove only fstab records whose source belongs to this allocation and
    # whose mountpoint (or swap type) matches the task. Preserve other lines.
    sources = set(nodes)
    for node in nodes.values():
        if node.get("uuid"):
            sources.add("UUID=" + node["uuid"])
    if vg:
        for node in nodes.values():
            if node["type"] == "lvm":
                # lsblk normally reports /dev/mapper/...; include LVM aliases.
                canonical = run(["readlink", "-e", "--", node["name"]]).strip()
                if canonical:
                    sources.add(canonical)
    fstab = run(["cat", "/etc/fstab"])
    filtered = []
    for line in fstab.splitlines(keepends=True):
        fields = line.split("#", 1)[0].split()
        if len(fields) >= 3:
            source = fields[0]
            if source.startswith("/dev/") and source not in sources:
                resolved = target.run(["readlink", "-e", "--", source])
                if resolved.success:
                    source = resolved.stdout.strip()
            if source in sources:
                if fields[1] != mount and fields[2] != "swap":
                    raise RuntimeError("unexpected fstab reference to allocated disk")
                continue
        filtered.append(line)
    for node in nodes.values():
        for point in filter(None, node["mountpoints"]):
            guard()
            run(["swapoff", node["name"]] if point == "[SWAP]" else ["umount", point])
    if "".join(filtered) != fstab:
        from core.remote_file import replace_remote_file
        if not replace_remote_file(target, "/etc/fstab", fstab, "".join(filtered)):
            raise RuntimeError("fstab changed or could not be updated")
        run(["systemctl", "daemon-reload"])
    if any(group for _, group in local_pvs):
        guard()
        run(["vgremove", "-y", vg])
    for device, _group in local_pvs:
        guard()
        run(["pvremove", "-y", device])
    for node in nodes.values():
        if node["type"] == "part":
            guard()
            run(["wipefs", "-a", node["name"]])
    for disk in disks:
        guard()
        run(["wipefs", "-a", disk])
        run(["partprobe", disk])
    return True, "Cleaned recorded remote practice disks"


def prepare_task(task):
    """Build real starting states for tasks that operate on an existing resource."""
    target = task.execution_target
    if not target.is_remote:
        return
    kind = task.id
    if kind not in ("fs_mount_001", "fs_unmount_001", "part_resize", "part_delete"):
        return
    device = task.params.get("device") or getattr(task, "device", None)
    if not execution_target.verify_allocated_disk(device, blank=True):
        raise RuntimeError("Cannot prepare an unverified practice disk")

    def run(command):
        result = target.run(command, timeout=30)
        if not result.success:
            raise RuntimeError(f"Could not prepare {kind}: {command[0]} failed")

    if kind in ("fs_mount_001", "fs_unmount_001"):
        run(["mkfs.ext4", device])
        if kind == "fs_unmount_001":
            run(["mkdir", "-p", task.mount_point])
            run(["mount", device, task.mount_point])
            task._was_mounted_before = True
        return

    from utils.helpers import partition_device
    run(["parted", "-s", device, "mklabel", "gpt"])
    number = task.params["part_num"]
    for n in range(1, number + 1):
        run(["parted", "-s", device, "mkpart", f"practice{n}", "ext4",
             f"{1 + (n - 1) * 50}MiB", f"{1 + n * 50}MiB"])
    run(["partprobe", device])
    run(["udevadm", "settle"])
    if kind == "part_resize":
        run(["mkfs.ext4", partition_device(device, number)])


SWAP_FILES = {"/swapfile", "/var/swap", "/swap.img"}


def record_swap_file(task):
    """Require a new practice swap file, never overwrite a live system swap."""
    target = task.execution_target
    if not target.is_remote or task.id != "swap_file_001":
        return
    path = task.swap_file
    if path not in SWAP_FILES:
        raise RuntimeError("Choose a supported disposable practice swap-file path")
    q = target._shell_quote(path)
    probe = target.run_script(f"if test -e {q} || test -L {q}; then echo present; else echo absent; fi")
    swaps = target.run(["swapon", "--show", "--noheadings", "--output", "NAME"])
    fstab = target.run(["cat", "/etc/fstab"])
    if (not probe.success or probe.stdout.strip() != "absent"
            or not swaps.success or path in swaps.stdout.splitlines()
            or not fstab.success or any(line.split("#", 1)[0].split()[:1] == [path]
                                       for line in fstab.stdout.splitlines())):
        raise RuntimeError("Swap file path is not verified as disposable; do not overwrite it")
    from tasks.troubleshooting import save_fault_state, load_fault_state
    if load_fault_state(task.id + SUFFIX):
        raise RuntimeError("Previous swap-file cleanup is pending")
    save_fault_state(task.id + SUFFIX, {"task_id": task.id, "host": target.host,
        "user": target.user, "vm_id": target.name, "swap_file": path})


def _cleanup_swap_file(target, info):
    path = info["swap_file"]
    if path not in SWAP_FILES:
        return False, "Unrecognized swap-file allocation"
    q = target._shell_quote(path)
    # No symlink, directory or multi-link file may be removed.
    probe = target.run_script(f"if test -L {q}; then echo unsafe; elif test -f {q}; "
                              f"then stat -c %h {q}; elif test -e {q}; then echo unsafe; else echo absent; fi")
    swaps = target.run(["swapon", "--show", "--noheadings", "--output", "NAME"])
    fstab = target.run(["cat", "/etc/fstab"])
    if not (probe.success and probe.stdout.strip() in ("1", "absent")
            and swaps.success and fstab.success):
        return False, "Could not safely inspect practice swap file"
    kept = []
    for line in fstab.stdout.splitlines(keepends=True):
        fields = line.split("#", 1)[0].split()
        if fields[:1] == [path]:
            if len(fields) < 4 or fields[2] != "swap":
                return False, "Unexpected fstab reference to swap file"
            continue
        kept.append(line)
    if path in swaps.stdout.splitlines() and not target.run(["swapoff", path]).success:
        return False, "Could not deactivate practice swap"
    from core.remote_file import replace_remote_file
    if not replace_remote_file(target, "/etc/fstab", fstab.stdout, "".join(kept)):
        return False, "Could not remove practice swap fstab entry"
    if probe.stdout.strip() != "absent" and not target.run(["rm", "--", path]).success:
        return False, "Could not remove practice swap file"
    return True, "Cleaned practice swap file"
