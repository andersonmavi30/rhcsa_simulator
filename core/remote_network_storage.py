"""Track and clean client-side NFS/autofs task resources, never the NFS server."""
from core.execution_target import lab_target

SUFFIX = "__remote_network_storage"
TASK_IDS = {"nfs_mount_001", "nfs_fstab_001", "autofs_basic_001", "autofs_home_001"}


def _read(target, command):
    result = target.run(command, timeout=20)
    if not result.success:
        raise RuntimeError(f"Could not verify {command[0]} on {target.host}")
    return result.stdout


def _file(target, path):
    # Distinguish an absent file from a failed SSH/read operation.
    quoted = target._shell_quote(path)
    result = target.run_script(
        f"if test -e {quoted} || test -L {quoted}; then "
        f"if test -f {quoted} && ! test -L {quoted}; then cat {quoted}; "
        "else exit 2; fi; else printf '__ABSENT__'; fi"
    )
    if not result.success:
        raise RuntimeError(f"Cannot inspect {path}")
    return None if result.stdout.strip() == "__ABSENT__" else result.stdout


def _mounts(target, mount):
    rows = []
    for line in _read(target, ["findmnt", "-rn", "-o", "TARGET,SOURCE,FSTYPE"]).splitlines():
        fields = line.split()
        if len(fields) != 3:
            raise RuntimeError("Unrecognized mount table")
        if fields[0] == mount or fields[0].startswith(mount.rstrip("/") + "/"):
            rows.append(fields)
    return rows


def record_task(task):
    target = task.execution_target
    if not target.is_remote or task.id not in TASK_IDS:
        return
    home = task.id == "autofs_home_001"
    auto = task.id.startswith("autofs")
    mount = "/home/guests" if home else (task.autofs_mount if auto else task.mount_point)
    export = task.home_export if home else task.nfs_export
    source = f"{task.nfs_server}:{export}"
    map_path = "/etc/auto.home" if home else (f"/etc/{task.map_name}" if auto else None)
    if map_path:
        import re
        if not re.fullmatch(r"/etc/auto\.[A-Za-z0-9_-]+", map_path):
            raise RuntimeError("Invalid practice automount map path")
    master_key = "/-" if auto and not home and task.map_type == "direct" else mount
    from tasks.troubleshooting import save_fault_state, load_fault_state, clear_fault_state
    record_id = task.id + SUFFIX
    info = {
        "task_id": task.id, "host": target.host, "user": target.user,
        "mount": mount, "source": source, "map_path": map_path,
        "master_key": master_key, "indirect": auto and master_key != "/-",
    }
    previous = load_fault_state(record_id)
    if previous:
        old = previous["restore_info"]
        if (old.get("host"), old.get("user")) != (target.host, target.user):
            raise RuntimeError("Previous allocation belongs to another VM; refusing to overwrite it")
        ok, message = cleanup_record(old)
        if not ok:
            raise RuntimeError(message)
        clear_fault_state(record_id)

    if auto:
        map_text = _file(target, map_path)
        master = _file(target, "/etc/auto.master") or ""
        _check_master(master, info)
        if map_text is not None:
            # The stock /etc/auto.home can be empty or comments-only. Keep that
            # baseline, rather than deleting a distribution-owned file.
            entries = _entries(map_text)
            if not entries:
                info["original_map"] = map_text
            else:
                # Recover abandoned configurations only when every entry
                # points to the exact simulator-owned export on the configured
                # NFS VM. Never remove a foreign user's automount map.
                if not export.startswith("/exports/rhcsa/"):
                    raise RuntimeError(f"{map_path} has an existing non-practice map")
                _check_map(map_text, info)
                # Record ownership before cleanup so an interruption is safe.
                save_fault_state(record_id, info)
                ok, message = cleanup_record(info)
                if not ok:
                    raise RuntimeError(message)
                clear_fault_state(record_id)
                master = _file(target, "/etc/auto.master") or ""
        if any(fields[:2] == [master_key, map_path] for fields in _entries(master)):
            raise RuntimeError(f"Existing autofs configuration for {mount}; clean its master entry first")
    if _mounts(target, mount):
        raise RuntimeError(f"{mount} already mounted. Clean the previous lab task before continuing.")
    fstab = _read(target, ["cat", "/etc/fstab"])
    if any(line.split("#", 1)[0].split()[1:2] == [mount] for line in fstab.splitlines()):
        raise RuntimeError(f"{mount} already configured in fstab")
    save_fault_state(record_id, info)


def _entries(text):
    return [fields for line in text.splitlines()
            if (fields := line.split("#", 1)[0].split())]


def _check_master(master, info):
    for fields in _entries(master):
        if len(fields) < 2:
            continue
        key, path = fields[:2]
        if path == info["map_path"] and key != info["master_key"]:
            raise RuntimeError("Automount map is used by another master entry")
        if key == info["mount"] and path != info["map_path"]:
            raise RuntimeError("Unexpected automount master entry")


def _check_map(text, info):
    key = "*" if info["indirect"] else info["mount"]
    expected = info["source"] + "/&" if info["indirect"] else info["source"]
    for fields in _entries(text):
        if len(fields) < 2 or fields[0] != key or fields[-1] != expected:
            raise RuntimeError("Unexpected automount map contents")



def _replace(target, path, old, new):
    from core.remote_file import replace_remote_file
    if not replace_remote_file(target, path, old, new):
        raise RuntimeError(f"Could not safely replace {path}")


def cleanup_record(info):
    from core import lab_machine
    cfg = lab_machine.load_config() or {}
    if (cfg.get("host"), cfg.get("user", "root")) != (info["host"], info["user"]):
        return False, "VM2 registration changed; NFS cleanup refused"
    target = lab_target(info["host"], info["user"])
    mount, source, map_path = info["mount"], info["source"], info["map_path"]
    try:
        rows = _mounts(target, mount)
        for dest, observed, fstype in rows:
            if fstype == "autofs" and map_path:
                continue
            expected = source + dest[len(mount):] if info["indirect"] else source
            if fstype not in ("nfs", "nfs4") or observed != expected:
                raise RuntimeError(f"Unexpected mount at {dest}")
        fstab = _read(target, ["cat", "/etc/fstab"])
        kept = []
        for line in fstab.splitlines(keepends=True):
            fields = line.split("#", 1)[0].split()
            if fields[1:2] == [mount]:
                if not (len(fields) >= 3 and fields[0] == source and fields[2] in ("nfs", "nfs4")):
                    raise RuntimeError("Unexpected fstab entry")
                continue
            kept.append(line)
        # Check map content before changing anything; preserve unrelated entries.
        map_text = _file(target, map_path) if map_path else None
        master = _file(target, "/etc/auto.master") if map_path else None
        if map_text is not None:
            _check_map(map_text, info)
        if master is not None:
            _check_master(master, info)
        for dest, _, fstype in sorted(rows, key=lambda r: len(r[0]), reverse=True):
            if fstype != "autofs":
                _read(target, ["umount", dest])
        _replace(target, "/etc/fstab", fstab, "".join(kept))
        if map_path:
            if master is not None:
                updated = "".join(line for line in master.splitlines(keepends=True)
                                  if line.split("#", 1)[0].split()[:2] != [info["master_key"], map_path])
                _replace(target, "/etc/auto.master", master, updated)
            if "original_map" in info:
                if map_text is None:
                    # The baseline cannot be safely restored if the original
                    # file disappeared (including its ownership and mode).
                    raise RuntimeError("Original automount map missing; manual recovery required")
                _replace(target, map_path, map_text, info["original_map"])
            elif map_text is not None:
                _read(target, ["rm", "--", map_path])
            active = target.run(["systemctl", "is-active", "autofs"])
            if active.success and active.stdout.strip() == "active":
                _read(target, ["systemctl", "reload", "autofs"])
            elif active.returncode != 3:
                raise RuntimeError("Cannot confirm autofs state")
        if _mounts(target, mount):
            raise RuntimeError(f"Mounts remain at {mount}; release them before retrying")
    except RuntimeError as exc:
        return False, str(exc)
    return True, f"Cleaned client configuration for {mount}"


def cleanup_task(task):
    from tasks.troubleshooting import load_fault_state, clear_fault_state
    state = load_fault_state(task.id + SUFFIX)
    if not state:
        return
    ok, message = cleanup_record(state["restore_info"])
    if ok:
        clear_fault_state(task.id + SUFFIX)
    return ok, message
