"""
Controlled reboot for registered RHCSA laboratory VMs.

Safety rules:
- Never reboot the local host.
- Remote reboot requires a registered lab machine.
- SSH connectivity is checked before reboot.
- Session recovery is saved before reboot.
- Reconnection uses timeout and bounded retries.
"""

import socket
import time

from core import lab_machine


class VMRebootError(RuntimeError):
    """Raised when a laboratory VM cannot be safely rebooted."""


class VMRebootController:
    def __init__(
        self,
        connect_timeout=15,
        boot_timeout=180,
        retry_interval=5,
        max_retries=36,
    ):
        self.connect_timeout = connect_timeout
        self.boot_timeout = boot_timeout
        self.retry_interval = retry_interval
        self.max_retries = max_retries

    def _registered_target(self, target):
        config = lab_machine.load_config() or {}

        if not target or not isinstance(target, dict):
            raise VMRebootError("No laboratory VM target was supplied")

        host = target.get("host")
        user = target.get("user", "root")

        if not host:
            raise VMRebootError("Laboratory VM has no host")

        if host != config.get("host"):
            raise VMRebootError(
                "Target is not the registered laboratory VM"
            )

        if user != config.get("user", "root"):
            raise VMRebootError(
                "Target user does not match the registered lab user"
            )

        return host, user

    def _reject_local_host(self, host):
        local_names = {
            socket.gethostname(),
            socket.getfqdn(),
            "localhost",
            "127.0.0.1",
            "::1",
        }

        if host in local_names:
            raise VMRebootError(
                "Refusing reboot: target resolves to the simulator host"
            )

        try:
            local_addresses = {
                info[4][0]
                for info in socket.getaddrinfo(
                    socket.gethostname(),
                    None,
                )
            }
            target_addresses = {
                info[4][0]
                for info in socket.getaddrinfo(host, None)
            }
        except socket.gaierror:
            return

        if local_addresses.intersection(target_addresses):
            raise VMRebootError(
                "Refusing reboot: target resolves to a local address"
            )

    def _assert_lab_connectivity(self, host, user):
        if not lab_machine.key_works(
            host=host,
            user=user,
            timeout=self.connect_timeout,
        ):
            raise VMRebootError(
                f"Laboratory VM is not reachable over SSH: {user}@{host}"
            )

    def reboot_registered_vm(self, target, context=None):
        """Safely reboot the registered remote laboratory VM."""
        host, user = self._registered_target(target)
        self._reject_local_host(host)
        self._assert_lab_connectivity(host, user)

        checkpoint = None
        if context is not None:
            checkpoint = context.save_recovery_checkpoint()

        # The connection may close before systemctl returns; that is expected.
        return_code, output = lab_machine.run(
            "systemctl reboot",
            host=host,
            user=user,
            timeout=self.connect_timeout,
        )

        if return_code not in (0, None):
            raise VMRebootError(
                f"Remote reboot command failed: {output.strip()}"
            )

        deadline = time.monotonic() + self.boot_timeout
        attempts = 0

        while time.monotonic() < deadline and attempts < self.max_retries:
            attempts += 1
            time.sleep(self.retry_interval)

            if lab_machine.key_works(
                host=host,
                user=user,
                timeout=self.connect_timeout,
            ):
                return {
                    "success": True,
                    "host": host,
                    "user": user,
                    "attempts": attempts,
                    "checkpoint": checkpoint,
                }

        raise VMRebootError(
            f"Laboratory VM did not return after reboot: "
            f"{user}@{host} "
            f"(timeout={self.boot_timeout}s, retries={attempts})"
        )
