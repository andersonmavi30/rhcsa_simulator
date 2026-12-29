"""
Safe command executor for RHCSA Simulator.
Provides security boundary for validation commands.
"""

import subprocess
import re
import logging
from dataclasses import dataclass
from typing import List, Optional
from config import settings


logger = logging.getLogger(__name__)


@dataclass
class ExecutionResult:
    """Result of command execution."""
    returncode: int
    stdout: str
    stderr: str
    success: bool
    error_message: Optional[str] = None

    def __bool__(self):
        """Allow boolean evaluation based on success."""
        return self.success


class SecurityError(Exception):
    """Raised when a security check fails."""
    pass


class ExecutionError(Exception):
    """Raised when command execution fails."""
    pass


class SafeCommandExecutor:
    """
    Safe command executor with whitelisting and timeout protection.

    This class provides a security boundary for all validation commands,
    ensuring only safe read-only operations are executed.
    """

    def __init__(self, timeout=None):
        """
        Initialize safe command executor.

        Args:
            timeout (int): Default timeout in seconds (default: from settings)
        """
        self.timeout = timeout or settings.COMMAND_TIMEOUT
        self.allowed_commands = settings.SAFE_VALIDATION_COMMANDS
        self.dangerous_patterns = settings.DANGEROUS_PATTERNS

    def execute(self, command, timeout=None, capture_output=True):
        """
        Safely execute a command with security checks.

        Args:
            command (List[str] or str): Command to execute
            timeout (int): Timeout in seconds (default: instance timeout)
            capture_output (bool): Whether to capture stdout/stderr

        Returns:
            ExecutionResult: Result of command execution

        Raises:
            SecurityError: If command fails security checks
            ExecutionError: If command execution fails
        """
        # Convert string to list if necessary
        if isinstance(command, str):
            command = command.split()

        if not command:
            raise ValueError("Command cannot be empty")

        # Use specified timeout or default
        exec_timeout = timeout or self.timeout

        # Security checks
        self._validate_command_security(command)

        # Log command execution (DEBUG level)
        logger.debug(f"Executing command: {' '.join(command)}")

        try:
            # If a remote ExecutionTarget is active for the current task
            # lifecycle, route the already-validated read-only command over
            # SSH instead of running it locally on VM1 (the controller).
            from core.execution_target import get_active_target

            active_target = get_active_target()
            if active_target is not None and active_target.is_remote:
                return active_target.run(command, timeout=timeout or max(self.timeout, 30))

            # Execute command locally with timeout
            result = subprocess.run(
                command,
                capture_output=capture_output,
                text=True,
                timeout=exec_timeout,
                check=False  # Don't raise exception on non-zero exit
            )

            logger.debug(f"Command exit code: {result.returncode}")

            return ExecutionResult(
                returncode=result.returncode,
                stdout=result.stdout.strip() if result.stdout else "",
                stderr=result.stderr.strip() if result.stderr else "",
                success=(result.returncode == 0)
            )

        except subprocess.TimeoutExpired as e:
            error_msg = f"Command timed out after {exec_timeout} seconds"
            logger.warning(error_msg)
            raise ExecutionError(error_msg) from e

        except FileNotFoundError as e:
            error_msg = f"Command not found: {command[0]}"
            logger.error(error_msg)
            return ExecutionResult(
                returncode=127,
                stdout="",
                stderr=error_msg,
                success=False,
                error_message=error_msg
            )

        except Exception as e:
            error_msg = f"Command execution failed: {str(e)}"
            logger.error(error_msg)
            raise ExecutionError(error_msg) from e

    def execute_safe(self, command, timeout=None):
        """
        Execute command and return result without raising exceptions.

        Args:
            command (List[str] or str): Command to execute
            timeout (int): Timeout in seconds

        Returns:
            ExecutionResult: Result (with success=False on error)
        """
        try:
            return self.execute(command, timeout)
        except (SecurityError, ExecutionError) as e:
            logger.warning(f"Safe execution failed: {e}")
            return ExecutionResult(
                returncode=-1,
                stdout="",
                stderr=str(e),
                success=False,
                error_message=str(e)
            )

    def _validate_command_security(self, command):
        """
        Validate command against security rules.

        Args:
            command (List[str]): Command to validate

        Raises:
            SecurityError: If command fails security checks
        """
        # Check if base command is in whitelist
        base_command = command[0].split('/')[-1]  # Get command name without path

        if base_command not in self.allowed_commands:
            raise SecurityError(
                f"Command '{base_command}' is not in the allowed list. "
                f"Only read-only validation commands are permitted."
            )

        # Check for dangerous patterns in full command
        full_command = ' '.join(command)
        for pattern in self.dangerous_patterns:
            if re.search(pattern, full_command, re.IGNORECASE):
                raise SecurityError(
                    f"Command contains dangerous pattern: {pattern}"
                )

        # Additional checks for specific commands
        self._validate_specific_commands(command)

    def _validate_specific_commands(self, command):
        """
        Perform additional validation for specific commands.

        Args:
            command (List[str]): Command to validate

        Raises:
            SecurityError: If command-specific check fails
        """
        base_cmd = command[0].split('/')[-1]

        # Ensure systemctl is read-only
        if base_cmd == 'systemctl':
            if len(command) < 2:
                return
            subcommand = command[1]
            if subcommand not in ['status', 'is-active', 'is-enabled',
                                 'is-failed', 'list-units', 'list-unit-files',
                                 'list-timers', 'show', 'cat',
                                 'list-dependencies', 'get-default']:
                raise SecurityError(
                    f"systemctl subcommand '{subcommand}' is not allowed. "
                    f"Only read-only operations permitted."
                )

        # Ensure crontab is read-only
        elif base_cmd == 'crontab':
            args = command[1:]
            valid = args == ['-l'] or (
                len(args) == 3 and (
                    (args[:2] == ['-l', '-u'] and not args[2].startswith('-')) or
                    (args[0] == '-u' and not args[1].startswith('-') and args[2] == '-l')
                ))
            if not valid:
                raise SecurityError("crontab must be used with -l (list) option only")

        # Ensure nmcli is read-only
        elif base_cmd == 'nmcli':
            if any(word in command for word in ['add', 'modify', 'delete', 'up', 'down']):
                raise SecurityError(
                    "nmcli modification commands are not allowed"
                )

        # Ensure cat is only used on safe files
        elif base_cmd == 'cat':
            if len(command) > 1:
                for arg in command[1:]:
                    if arg.startswith('-'):
                        continue
                    # Only allow reading specific system files
                    safe_paths = [
                        '/etc/passwd',
                        '/etc/group',
                        '/etc/hosts',
                        '/etc/hostname',
                        '/etc/resolv.conf',
                        '/etc/fstab',
                        '/etc/auto.master',
                        '/etc/auto.shares',
                        '/etc/auto.home',
                        '/etc/auto.data',
                        '/etc/yum.repos.d/',
                        '/proc/',
                        '/sys/',
                    ]
                    if not any(arg.startswith(path) for path in safe_paths):
                        logger.warning(f"Attempting to read potentially unsafe file: {arg}")

        # Ensure find is used safely
        elif base_cmd == 'find':
            if set(command) & {'-exec', '-execdir', '-ok', '-okdir', '-delete', '-fprint', '-fprint0', '-fprintf', '-fls'}:
                raise SecurityError(
                    "find command with -exec or -delete is not allowed"
                )

        # Ensure firewall-cmd is read-only
        elif base_cmd == 'firewall-cmd':
            cmd_str = ' '.join(command)

            # Allow --permanent only with read-only commands (--list-*, --get-*)
            is_query = any(q in cmd_str for q in ['--list-', '--get-', '--query-'])

            # Block modifying operations
            modify_flags = ['--add-', '--remove-', '--delete', '--set-default-zone',
                           '--change-interface', '--add-interface', '--remove-interface',
                           '--reload', '--complete-reload']

            if any(flag in cmd_str for flag in modify_flags):
                raise SecurityError(
                    "firewall-cmd modification commands are not allowed. "
                    "Only read-only query operations permitted."
                )

            # Block --permanent unless it's a query operation
            if '--permanent' in cmd_str and not is_query:
                raise SecurityError(
                    "firewall-cmd --permanent is only allowed with query operations."
                )

        # Only the exact inspection form used by partition validators.
        elif base_cmd == 'parted':
            if not (len(command) == 4 and command[1] == '-s'
                    and re.fullmatch(r'/dev/[A-Za-z0-9_./+-]+', command[2])
                    and command[3] == 'print'):
                raise SecurityError("parted is only allowed for print/query operations")

        # Ensure fdisk is read-only
        elif base_cmd == 'fdisk':
            if '-l' not in command:
                raise SecurityError(
                    "fdisk is only allowed with -l (list) option"
                )

        # Ensure mdadm is read-only
        elif base_cmd == 'mdadm':
            cmd_str = ' '.join(command)
            read_ops = ['--detail', '--examine', '--query', '-D', '-E', '-Q']
            if not any(op in cmd_str for op in read_ops):
                raise SecurityError(
                    "mdadm is only allowed for detail/examine/query operations"
                )

        # Ensure dnf/yum is read-only
        elif base_cmd in ['dnf', 'yum']:
            if len(command) < 2:
                return
            subcommand = command[1]
            if subcommand == "--noplugins":
                if command[2:] not in (["-q", "repolist", "--enabled"], ["-q", "repolist", "--disabled"]):
                    raise SecurityError("Only plugin-free repository listing is permitted")
                return

            # Allow only read-only DNF/YUM group queries.
            if subcommand == '--showduplicates':
                if len(command) != 4 or command[2] != 'list' or command[3].startswith('-'):
                    raise SecurityError("dnf --showduplicates is allowed only for package listing")
                return

            if subcommand == "group":
                if len(command) < 3:
                    raise SecurityError(
                        f"{base_cmd} group requires list or info"
                    )

                group_subcommand = command[2]

                if group_subcommand not in {"list", "info"}:
                    raise SecurityError(
                        f"{base_cmd} group subcommand "
                        f"'{group_subcommand}' is not allowed. "
                        "Only 'list' and 'info' are read-only."
                    )

                return

            read_only_ops = ['list', 'info', 'search', 'check', 'check-update',
                            'provides', 'whatprovides', 'repolist', 'repoinfo',
                            'module', 'history', 'deplist']
            if subcommand not in read_only_ops:
                raise SecurityError(
                    f"dnf/yum subcommand '{subcommand}' is not allowed. "
                    f"Only read-only operations permitted."
                )

        # Containers: inspection only. The candidate's containers, images,
        # volumes and generated systemd units are all things we look at and
        # never touch — `podman rm` on a graded container would destroy the
        # very state the check is about.
        elif base_cmd == 'podman':
            if len(command) < 2:
                return
            subcommand = command[1]
            read_only_ops = ['ps', 'images', 'image', 'inspect', 'container',
                             'volume', 'port', 'info', 'version', 'healthcheck',
                             'diff', 'top', 'logs', 'mount', 'stats', 'history',
                             'search', 'pod', 'network', 'system']
            if subcommand not in read_only_ops:
                raise SecurityError(
                    f"podman subcommand '{subcommand}' is not allowed. "
                    f"Only read-only operations permitted."
                )
            # Sub-subcommands that mutate (podman image rm, volume prune, ...)
            mutating = {'rm', 'rmi', 'prune', 'create', 'remove', 'import',
                        'load', 'pull', 'push', 'build', 'tag', 'untag',
                        'export', 'save', 'reset'}
            if len(command) > 2 and command[2] in mutating:
                raise SecurityError(
                    f"podman {subcommand} {command[2]} modifies state and is "
                    f"not allowed"
                )

        elif base_cmd == 'skopeo':
            if len(command) < 2:
                return
            if command[1] not in ['inspect', 'list-tags']:
                raise SecurityError(
                    f"skopeo subcommand '{command[1]}' is not allowed. "
                    f"Only inspect/list-tags permitted."
                )

        # RPM's options are tokens, not substrings of package names. In
        # particular "vim-enhanced" contains "-e", but is not an erase flag.
        elif base_cmd == 'rpm':
            query_modes = {"-q", "--query", "-qa", "-qi", "-ql", "-qf", "-qp",
                           "-qR", "-qc", "-qd", "-qip", "-qlp"}
            if len(command) < 2 or command[1] not in query_modes:
                raise SecurityError("rpm is only allowed for query operations (-q)")
            rest = iter(command[2:])
            for token in rest:
                if token in ("--queryformat", "--qf"):
                    if next(rest, None) is None:
                        raise SecurityError("Missing RPM query format")
                elif token.startswith("-") and not token.startswith(("--queryformat=", "--qf=")):
                    raise SecurityError("rpm install/upgrade/erase operations are not allowed")

        # Ensure timedatectl is read-only
        elif base_cmd == 'timedatectl':
            if len(command) < 2:
                return  # Just 'timedatectl' is safe (shows status)
            subcommand = command[1]
            if subcommand not in ['status', 'show', 'list-timezones', 'timesync-status']:
                raise SecurityError(
                    f"timedatectl subcommand '{subcommand}' is not allowed. "
                    f"Only read-only operations permitted."
                )

        # Ensure chronyc is read-only
        elif base_cmd == 'chronyc':
            if len(command) < 2:
                return
            subcommand = command[1]
            read_only_ops = ['sources', 'sourcestats', 'tracking', 'ntpdata',
                            'activity', 'serverstats', 'clients']
            if subcommand not in read_only_ops:
                raise SecurityError(
                    f"chronyc subcommand '{subcommand}' is not allowed. "
                    f"Only read-only operations permitted."
                )

        # Ensure stratis is read-only
        elif base_cmd == 'stratis':
            if len(command) < 2:
                return
            # Block create/destroy operations
            cmd_str = ' '.join(command)
            if any(op in cmd_str for op in ['create', 'destroy', 'add-data', 'add-cache']):
                raise SecurityError(
                    "stratis create/destroy operations are not allowed. "
                    "Only list operations permitted."
                )

        # Ensure bash is only used for script checking
        elif base_cmd == 'bash':
            if len(command) != 3 or command[1] != '-n' or command[2].startswith('-'):
                raise SecurityError("bash is only allowed with -n (syntax check) option")

        # Ensure sshd is only used to inspect/test config, never to start/reload the daemon
        elif base_cmd == 'ssh-keygen':
            if len(command) != 6 or command[1:5] != ['-y', '-P', '', '-f']:
                raise SecurityError("ssh-keygen is only allowed to derive the public key from an unencrypted key")

        elif base_cmd in ('cmp', 'diff'):
            expected = '-s' if base_cmd == 'cmp' else '-qr'
            if len(command) != 5 or command[1:3] != [expected, '--']:
                raise SecurityError(f"{base_cmd} is only allowed for read-only comparisons")

        elif base_cmd == 'mount':
            if len(command) != 1:
                raise SecurityError("mount validation is restricted to listing existing mounts")

        elif base_cmd == 'grubby':
            if len(command) != 2 or not command[1].startswith('--info='):
                raise SecurityError("grubby is only allowed for read-only kernel entry queries")

        elif base_cmd == 'tar':
            if len(command) != 3 or command[1] != '-tf' or not command[2].startswith('/'):
                raise SecurityError("tar is only allowed to list an archive")

        elif base_cmd == 'restorecon':
            if len(command) != 3 or command[1] != '-Rvn':
                raise SecurityError("restorecon is only allowed in dry-run mode")

        elif base_cmd == 'curl':
            if command[1:] != ['-s', '-o', '/dev/null', '-w', '%{http_code}', 'http://localhost']:
                raise SecurityError("curl is only allowed to probe localhost HTTP status")

        elif base_cmd == 'uname':
            if command[1:] not in (['-r'], ['-m']):
                raise SecurityError("uname is only allowed to report kernel release or architecture")

        elif base_cmd == 'lsinitrd':
            if len(command) != 2 or not re.fullmatch(r'/boot/initramfs-[A-Za-z0-9_.+\-]+\.img', command[1]):
                raise SecurityError("lsinitrd is only allowed to inspect a boot initramfs")

        elif base_cmd == 'tuned-adm':
            if command[1:] not in (['active'], ['list']):
                raise SecurityError("tuned-adm is only allowed to report profiles")

        elif base_cmd == 'sshd':
            if '-t' not in command and '-T' not in command:
                raise SecurityError(
                    "sshd is only allowed with -t (test configuration) or -T (dump effective configuration)"
                )

        # Ensure sudo is only used to list privileges, never to run a command
        elif base_cmd == 'sudo':
            if '-l' not in command:
                raise SecurityError(
                    "sudo is only allowed with -l (list privileges) option"
                )

        # Ensure visudo is only used to check syntax, never to edit
        elif base_cmd == 'visudo':
            if '-c' not in command and '-cf' not in command:
                raise SecurityError(
                    "visudo is only allowed with -c (check syntax) option"
                )

    def can_execute(self, command):
        """
        Check if a command can be executed without actually running it.

        Args:
            command (List[str] or str): Command to check

        Returns:
            bool: True if command passes security checks
        """
        if isinstance(command, str):
            command = command.split()

        try:
            self._validate_command_security(command)
            return True
        except SecurityError:
            return False


# Global executor instance
_executor = None


def get_executor():
    """
    Get the global SafeCommandExecutor instance.

    Returns:
        SafeCommandExecutor: Global executor instance
    """
    global _executor
    if _executor is None:
        _executor = SafeCommandExecutor()
    return _executor


def execute_safe(command, timeout=None):
    """
    Convenience function to execute command with global executor.

    Args:
        command (List[str] or str): Command to execute
        timeout (int): Optional timeout

    Returns:
        ExecutionResult: Execution result
    """
    executor = get_executor()
    return executor.execute_safe(command, timeout)
