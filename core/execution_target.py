"""
Execution targets for local and remote RHCSA task operations.

A task uses one target for setup, validation, fault injection and cleanup.
The local target preserves the existing behavior. The remote target sends
scripts through core.lab_machine using key-based SSH.
"""

import contextlib
import contextvars
import shlex
import subprocess
from dataclasses import dataclass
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


def get_free_practice_disks(count=1, timeout=30, exclude=None):
    """Return up to `count` unused whole disks from the active execution target.

    Checks both that the disk itself has no mountpoint and that it has no child
    partitions/LVs underneath it, so OS disks (e.g. /dev/sda, /dev/nvme0n1) are
    never returned.
    """
    target = get_active_target()
    runner = target if target is not None else local_target(timeout=timeout)
    excluded = set(exclude or ())

    result = runner.run(
        ["lsblk", "-dnpo", "NAME,TYPE,MOUNTPOINT"],
        timeout=timeout,
    )
    if not result.success:
        return []

    disks = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) < 2:
            continue

        device, device_type = fields[:2]
        mountpoint = fields[2] if len(fields) > 2 else ""

        if device in excluded or device_type != "disk" or mountpoint:
            continue

        children = runner.run(
            ["lsblk", "-nr", "-o", "NAME", device],
            timeout=timeout,
        )
        if children.returncode == 0 and len(children.stdout.splitlines()) == 1:
            disks.append(device)
            if len(disks) >= count:
                break

    return disks


def get_free_practice_disk(timeout=30, exclude=None):
    """Return an unused whole disk from the active execution target."""
    disks = get_free_practice_disks(count=1, timeout=timeout, exclude=exclude)
    return disks[0] if disks else None


@dataclass
class ExecutionTarget:
    """Common command-execution interface for a task."""

    name: str = "local"
    host: Optional[str] = None
    user: str = "root"
    timeout: int = 120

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
                returncode = 1

            return ExecutionResult(
                returncode=returncode,
                stdout=output if returncode == 0 else "",
                stderr="" if returncode == 0 else output,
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
                returncode = 1

            return ExecutionResult(
                returncode=returncode,
                stdout=output if returncode == 0 else "",
                stderr="" if returncode == 0 else output,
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
        or getattr(task, "requires_nfs_server", False)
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

    lab_cfg = lab_machine.load_config() or {}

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
