"""
Execution targets for local and remote RHCSA task operations.

A task uses one target for setup, validation, fault injection and cleanup.
The local target preserves the existing behavior. The remote target sends
scripts through core.lab_machine using key-based SSH.
"""

import contextlib
import json
import re
import contextvars
import shlex
import subprocess
from dataclasses import dataclass, field
from typing import Optional

from validators.safe_executor import ExecutionResult


TARGET_ROLES = {
    "controller": "vm1",
    "practice_vm": "vm2",
    "rescue_vm": "vm3",
}

_active_target: contextvars.ContextVar = contextvars.ContextVar(
    "rhcsa_active_execution_target",
    default=None,
)


def get_active_target():
    """Return the active ExecutionTarget for the current execution context."""
    return _active_target.get()


def set_active_target(target):
    """Set the active ExecutionTarget and return a reset token."""
    return _active_target.set(target)


def reset_active_target(token):
    """Restore the previous active ExecutionTarget using a context token."""
    _active_target.reset(token)


@contextlib.contextmanager
def use_execution_target(target):
    """Run a block with `target` as the active ExecutionTarget.

    Passing None leaves the current active target unchanged.
    """
    if target is None:
        yield None
        return
    token = _active_target.set(target)
    try:
        yield target
    finally:
        _active_target.reset(token)


def run_on_active_target(command, timeout=120):
    """Execute a command on the active ExecutionTarget, defaulting to local."""
    target = get_active_target()
    if target is not None:
        return target.run(command, timeout=timeout)
    return local_target(timeout=timeout).run(command, timeout=timeout)


def run_compat(command, capture_output=True, text=True, timeout=120, check=False):
    """subprocess.run-compatible wrapper routed through the active ExecutionTarget."""
    _ = (capture_output, text, check)
    return run_on_active_target(command, timeout=timeout)


def popen_detached(command, timeout=30):
    """Start a detached background process on the active ExecutionTarget."""
    target = get_active_target()
    if target is not None and target.is_remote:
        quoted = " ".join(target._shell_quote(part) for part in command)
        return target.run_script(f"nohup {quoted} >/dev/null 2>&1 &", timeout=timeout)
    return subprocess.Popen(list(command))


REMOTE_DISK_CONFIG = "/var/lib/rhcsa-simulator/practice_devices.conf"


def _remote_disk_allowlist(runner, timeout=30):
    """Read the explicit VM-local authorization, never the controller's file."""
    result = runner.run(["cat", REMOTE_DISK_CONFIG], timeout=timeout)
    if not result.success:
        return []
    try:
        config = json.loads(result.stdout)
        devices = config.get("devices", [])
        if config.get("mode") != "real" or not isinstance(devices, list):
            return []
        return [d for d in devices if isinstance(d, str)
                and re.fullmatch(r"/dev/disk/by-id/[A-Za-z0-9_.:+-]+", d)]
    except (ValueError, AttributeError, TypeError):
        return []


def _remote_disk_identity(runner, path, timeout=30):
    result = runner.run(["readlink", "-e", "--", path], timeout=timeout)
    device = result.stdout.strip() if result.success else ""
    return device if re.fullmatch(r"/dev/[A-Za-z0-9_-]+", device) else None


def _blank_remote_disk(runner, device, timeout=30):
    """Fail closed on unknown topology, signatures, capacity or read-only disks."""
    result = runner.run(
        ["lsblk", "--json", "--bytes", "--paths", "--output",
         "NAME,TYPE,SIZE,MOUNTPOINT,FSTYPE,PTTYPE,RO", device], timeout=timeout)
    if not result.success:
        return False
    try:
        rows = json.loads(result.stdout)["blockdevices"]
        if len(rows) != 1:
            return False
        disk = rows[0]
        if not (disk["name"] == device and disk["type"] == "disk"
                and int(disk["size"]) >= 500 * 1024 * 1024
                and not disk["mountpoint"] and not disk["fstype"]
                and not disk["pttype"] and disk["ro"] in (False, 0, "0")
                and not disk.get("children")):
            return False
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    signatures = runner.run(
        ["wipefs", "--no-act", "--noheadings", "--output", "TYPE", device],
        timeout=timeout)
    return signatures.success and not signatures.stdout.strip()


def get_free_practice_disks(count=1, timeout=30, exclude=None):
    """Allocate only explicitly authorized blank disks on the active remote VM.

    Remote users configure stable /dev/disk/by-id links on that VM. A device
    with no mounts is not necessarily empty. Missing or ambiguous probes
    must never select another host's disk.
    """
    target = get_active_target()
    if target is None or not target.is_remote:
        from utils.helpers import get_all_practice_devices
        return [d for d in get_all_practice_devices()
                if d not in set(exclude or ())][:count]
    excluded = set(exclude or ()) | getattr(target, "reserved_disks", set())
    disks = []
    identities = {}
    for stable in _remote_disk_allowlist(target, timeout):
        device = _remote_disk_identity(target, stable, timeout)
        if not device or device in excluded or device in disks:
            continue
        if not _blank_remote_disk(target, device, timeout):
            continue
        disks.append(device)
        identities[device] = stable
        if count is not None and len(disks) >= count:
            break
    if count is not None and len(disks) != count:
        return []
    target.disk_identities.update(identities)
    return disks


def get_free_practice_disk(timeout=30, exclude=None):
    disks = get_free_practice_disks(count=1, timeout=timeout, exclude=exclude)
    return disks[0] if disks else None


def verify_allocated_disk(device, blank=False):
    """Verify stable authorization still refers to the allocated remote disk."""
    target = get_active_target()
    if target is None or not target.is_remote:
        from utils import disk_safety, helpers
        config = helpers.get_practice_device_config() or {}
        configured = config.get("devices", [])
        return bool(device and (disk_safety.is_owned_loop(device) or (
            config.get("mode") == "real" and isinstance(configured, list)
            and disk_safety.is_explicit_real_disk(device, configured))))
    stable = target.disk_identities.get(device)
    if not stable or stable not in _remote_disk_allowlist(target):
        return False
    if _remote_disk_identity(target, stable) != device:
        return False
    return not blank or _blank_remote_disk(target, device)


@dataclass
class ExecutionTarget:
    """Common command-execution interface for a task."""

    name: str = "local"
    host: Optional[str] = None
    user: str = "root"
    timeout: int = 120
    disk_identities: dict = field(default_factory=dict)
    reserved_disks: set = field(default_factory=set)
    validation_error: Optional[str] = None

    @property
    def is_remote(self):
        return self.name != "local"

    def run(self, command, timeout=None):
        """Execute one command on the selected target."""
        timeout = timeout or self.timeout

        if isinstance(command, str):
            command_list = [command]
        else:
            command_list = list(command)

        if not command_list:
            return ExecutionResult(
                returncode=1,
                stdout="",
                stderr="empty command",
                success=False,
                error_message="empty command",
            )

        if self.is_remote:
            from core import lab_machine

            script = " ".join(
                self._shell_quote(value) for value in command_list
            )

            returncode, output = lab_machine.run(
                script,
                host=self.host,
                user=self.user,
                timeout=timeout,
            )

            if returncode is None:
                returncode = 255
            if returncode in (124, 126, 127, 255):
                self.validation_error = f"{self.name}: {command_list[0]} failed (exit {returncode})"

            return ExecutionResult(
                returncode=returncode,
                stdout=getattr(output, "stdout", output if returncode != 255 else ""),
                stderr=getattr(output, "stderr", "" if returncode == 0 else output),
                success=returncode == 0,
            )

        try:
            result = subprocess.run(
                command_list,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )

            return ExecutionResult(
                returncode=result.returncode,
                stdout=(result.stdout or "").strip(),
                stderr=(result.stderr or "").strip(),
                success=result.returncode == 0,
            )

        except subprocess.TimeoutExpired:
            return ExecutionResult(
                returncode=124,
                stdout="",
                stderr=f"command timed out after {timeout} seconds",
                success=False,
                error_message="command timeout",
            )

        except OSError as exc:
            return ExecutionResult(
                returncode=127,
                stdout="",
                stderr=str(exc),
                success=False,
                error_message=str(exc),
            )

    def safe_command(self, command, timeout=None):
        """
        Execute a read-only validation command on the assigned target.

        The existing SafeCommandExecutor performs the security checks.
        Approved remote commands are then sent through SSH.
        """
        from validators.safe_executor import SafeCommandExecutor

        executor = SafeCommandExecutor()
        exec_timeout = timeout or self.timeout

        if isinstance(command, str):
            try:
                command_list = shlex.split(command)
            except ValueError as exc:
                return ExecutionResult(
                    returncode=-1,
                    stdout="",
                    stderr=str(exc),
                    success=False,
                    error_message=str(exc),
                )
        else:
            command_list = list(command)

        if not command_list:
            return ExecutionResult(
                returncode=-1,
                stdout="",
                stderr="empty command",
                success=False,
                error_message="empty command",
            )

        try:
            executor._validate_command_security(command_list)
        except Exception as exc:
            return ExecutionResult(
                returncode=-1,
                stdout="",
                stderr=str(exc),
                success=False,
                error_message=str(exc),
            )

        if not self.is_remote:
            return executor.execute_safe(
                command_list,
                timeout=exec_timeout,
            )

        return self.run(command_list, timeout=exec_timeout)

    def run_script(self, script, timeout=None):
        """Execute a complete shell script on the selected target."""
        timeout = timeout or self.timeout

        if self.is_remote:
            from core import lab_machine

            returncode, output = lab_machine.run(
                script,
                host=self.host,
                user=self.user,
                timeout=timeout,
            )

            if returncode is None:
                returncode = 255
            if returncode in (124, 126, 127, 255):
                self.validation_error = f"{self.name}: remote script failed (exit {returncode})"

            return ExecutionResult(
                returncode=returncode,
                stdout=getattr(output, "stdout", output if returncode != 255 else ""),
                stderr=getattr(output, "stderr", "" if returncode == 0 else output),
                success=returncode == 0,
            )

        try:
            result = subprocess.run(
                ["bash", "-c", script],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )

            return ExecutionResult(
                returncode=result.returncode,
                stdout=(result.stdout or "").strip(),
                stderr=(result.stderr or "").strip(),
                success=result.returncode == 0,
            )

        except subprocess.TimeoutExpired:
            return ExecutionResult(
                returncode=124,
                stdout="",
                stderr=f"script timed out after {timeout} seconds",
                success=False,
                error_message="script timeout",
            )

        except OSError as exc:
            return ExecutionResult(
                returncode=127,
                stdout="",
                stderr=str(exc),
                success=False,
                error_message=str(exc),
            )

    @staticmethod
    def _shell_quote(value):
        """Quote one command argument for a remote shell."""
        value = str(value)
        return "'" + value.replace("'", "'\"'\"'") + "'"


def local_target(timeout=120):
    """Return the controller-local execution target."""
    return ExecutionTarget(
        name="local",
        timeout=timeout,
    )


def lab_target(host, user="root", name="vm2", timeout=120):
    """Return an SSH-backed execution target for a lab VM."""
    return ExecutionTarget(
        name=name,
        host=host,
        user=user,
        timeout=timeout,
    )


def target_for_task(task, timeout=120):
    """
    Resolve the execution target for a task.

    Normal tasks use VM2, NFS tasks use VM3, and the local controller
    remains the fallback when no remote configuration exists.
    """
    from core import lab_machine, nfs_server

    explicit_role = getattr(task, "execution_role", None)
    if explicit_role == "controller":
        return local_target(timeout=timeout), "vm1"

    wants_rescue = (
        explicit_role == "rescue_vm"
        or (explicit_role is None and getattr(task, "requires_nfs_server", False))
    )
    if wants_rescue:
        nfs_cfg = nfs_server.load_config() or {}

        if nfs_cfg.get("local"):
            return local_target(timeout=timeout), "vm1"

        if nfs_cfg.get("host"):
            return (
                lab_target(
                    nfs_cfg["host"],
                    user=nfs_cfg.get("user", "root"),
                    name="vm3",
                    timeout=timeout,
                ),
                "vm3",
            )
        raise RuntimeError("VM3 is required for this task but is not registered")

    lab_cfg = lab_machine.load_config() or {}
    # An implicitly adopted NFS link is not a distinct practice VM. Legacy
    # NFS-only installations run client operations on the controller.
    if lab_cfg.get("adopted_from") == "nfs_server" and (
            explicit_role == "practice_vm" or not getattr(task, "requires_lab_machine", False)):
        return local_target(timeout=timeout), "vm1"


    if lab_cfg.get("host"):
        return (
            lab_target(
                lab_cfg["host"],
                user=lab_cfg.get("user", "root"),
                name="vm2",
                timeout=timeout,
            ),
            "vm2",
        )

    return local_target(timeout=timeout), "vm1"


def list_remote_blank_disks(target, timeout=30):
    """Return (stable identifier, device) pairs for explicit user selection."""
    if not target.is_remote:
        return []
    result = target.run(["ls", "-1", "/dev/disk/by-id"], timeout=timeout)
    if not result.success:
        return []
    choices = []
    seen = set()
    for name in sorted(result.stdout.splitlines()):
        if not re.fullmatch(r"[A-Za-z0-9_.:+-]+", name):
            continue
        stable = "/dev/disk/by-id/" + name
        device = _remote_disk_identity(target, stable, timeout)
        if device and device not in seen and _blank_remote_disk(target, device, timeout):
            choices.append((stable, device))
            seen.add(device)
    return choices


def save_remote_disk_pool(target, choices):
    """Persist only the user's explicit selections on the registered practice VM."""
    if not target.is_remote or not choices:
        return False
    for stable, device in choices:
        if (_remote_disk_identity(target, stable) != device
                or not _blank_remote_disk(target, device)):
            return False
    config = json.dumps({"mode": "real", "devices": [stable for stable, _ in choices]})
    # Write only configuration, not block devices. Use atomic replace and mode 0600.
    script = (
        "import os,sys,tempfile; p=sys.argv[1]; "
        "os.makedirs(os.path.dirname(p),exist_ok=True); "
        "fd,tmp=tempfile.mkstemp(dir=os.path.dirname(p)); "
        "os.write(fd,sys.argv[2].encode()); os.close(fd); os.replace(tmp,p)"
    )
    return target.run(["python3", "-c", script, REMOTE_DISK_CONFIG, config]).success
