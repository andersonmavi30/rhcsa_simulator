"""
Execution targets for local and remote RHCSA task operations.

A task uses one target for setup, validation, fault injection and cleanup.
The local target preserves the existing behavior. The remote target sends
scripts through core.lab_machine using key-based SSH.
"""

import subprocess
from dataclasses import dataclass
from typing import Optional

from validators.safe_executor import ExecutionResult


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
            command_list = command.split()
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

    if getattr(task, "requires_nfs_server", False):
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
