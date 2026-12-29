"""
Controlled reboot for registered RHCSA laboratory VMs.

Safety rules:
- Never reboot the local host.
- Remote reboot requires a registered lab machine.
- SSH connectivity is checked before reboot.
- Session recovery is saved before reboot.
- Reconnection uses timeout and bounded retries.
"""

import hashlib
import ipaddress
import socket
import subprocess
import time

from core import lab_machine


class VMRebootError(RuntimeError):
    """Raised when a laboratory VM cannot be safely rebooted."""


class VMRebootController:
    STATES = (
        "pending",
        "reboot_requested",
        "waiting_for_ssh",
        "system_ready",
        "validation_started",
        "validation_complete",
        "failed",
    )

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
            "localhost",
            "127.0.0.1",
            "::1",
        }

        if host in local_names:
            raise VMRebootError(
                "Refusing reboot: target resolves to the simulator host"
            )

        try:
            target_ip = ipaddress.ip_address(host)
        except ValueError:
            target_ip = None

        try:
            result = subprocess.run(
                ["ip", "-o", "addr", "show"],
                check=False,
                capture_output=True,
                text=True,
                timeout=3,
            )

            local_addresses = set()

            for line in result.stdout.splitlines():
                parts = line.split()

                for index, value in enumerate(parts):
                    if value in {"inet", "inet6"} and index + 1 < len(parts):
                        address = parts[index + 1].split("/", 1)[0]
                        local_addresses.add(address)

            if target_ip is not None:
                target_addresses = {str(target_ip)}
            else:
                target_addresses = {
                    info[4][0]
                    for info in socket.getaddrinfo(host, None)
                }

        except (
            OSError,
            subprocess.SubprocessError,
            socket.gaierror,
        ):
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

    def wait_for_vm_ready(
        self,
        target,
        expected_hostname=None,
        expected_fingerprint=None,
        previous_boot_id=None,
    ):
        """Wait for SSH and validate the expected laboratory VM identity."""
        started = time.monotonic()
        states = ["pending"]
        host, user = self._registered_target(target)
        self._reject_local_host(host)

        states.append("waiting_for_ssh")
        attempts = 0

        while (
            time.monotonic() - started < self.boot_timeout
            and attempts < self.max_retries
        ):
            attempts += 1
            time.sleep(self.retry_interval)


            ok, values, output = lab_machine.read_values(
                """
                printf 'HOSTNAME=%s\n' "$(timeout 5 hostname -f 2>/dev/null || hostname)"
                printf 'MACHINE_ID=%s\n' "$(cat /etc/machine-id 2>/dev/null)"
                printf 'BOOT_ID=%s\n' "$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)"
                printf 'SYSTEM_STATE=%s\n' "$(timeout 5 systemctl is-system-running 2>/dev/null)"
                """,
                host=host,
                user=user,
                timeout=self.connect_timeout,
            )

            if ok or values:
                states.append("system_ready")

            if not ok and not values:
                continue

            states.append("validation_started")

            hostname = values.get("HOSTNAME", "")
            machine_id = values.get("MACHINE_ID", "")
            system_state = values.get("SYSTEM_STATE", "")

            if expected_hostname and hostname != expected_hostname:
                states.append("failed")

                return {
                    "success": False,
                    "state": "failed",
                    "error": "Hostname mismatch",
                    "hostname": hostname,
                    "expected_hostname": expected_hostname,
                    "attempts": attempts,
                    "duration_seconds": round(
                        time.monotonic() - started,
                        2,
                    ),
                    "states": states,
                }

            fingerprint = (
                hashlib.sha256(
                    machine_id.encode("utf-8")
                ).hexdigest()
                if machine_id
                else None
            )

            if (
                expected_fingerprint
                and fingerprint != expected_fingerprint
            ):
                states.append("failed")

                return {
                    "success": False,
                    "state": "failed",
                    "error": "VM fingerprint mismatch",
                    "fingerprint": fingerprint,
                    "attempts": attempts,
                    "duration_seconds": round(
                        time.monotonic() - started,
                        2,
                    ),
                    "states": states,
                }

            boot_id = values.get("BOOT_ID", "")
            if previous_boot_id and (not boot_id or boot_id == previous_boot_id):
                continue
            if system_state not in {
                "running",
                "degraded",
            }:
                continue

            states.append("validation_complete")

            return {
                "success": True,
                "state": "validation_complete",
                "host": host,
                "user": user,
                "hostname": hostname,
                "fingerprint": fingerprint,
                "system_state": system_state,
                "boot_id": boot_id,
                "attempts": attempts,
                "duration_seconds": round(
                    time.monotonic() - started,
                    2,
                ),
                "states": states,
            }

        states.append("failed")

        return {
            "success": False,
            "state": "failed",
            "error": "VM did not become ready before timeout",
            "attempts": attempts,
            "duration_seconds": round(
                time.monotonic() - started,
                2,
            ),
            "states": states,
        }

    def reboot_registered_vm(self, target, context=None):
        """Safely reboot the registered remote laboratory VM."""
        host, user = self._registered_target(target)
        self._reject_local_host(host)
        self._assert_lab_connectivity(host, user)

        checkpoint = None

        if context is not None:
            checkpoint = context.save_recovery_checkpoint()

        return_code, output = lab_machine.run(
            "systemctl reboot",
            host=host,
            user=user,
            timeout=self.connect_timeout,
        )

        if return_code not in (0, None, 255):
            raise VMRebootError(
                f"Remote reboot command failed: {output.strip()}"
            )

        deadline = time.monotonic() + self.boot_timeout
        attempts = 0

        while (
            time.monotonic() < deadline
            and attempts < self.max_retries
        ):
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

    def reboot_verified_vm(self, target, context=None):
        """Reboot only registered VM2; require changed boot ID and same machine."""
        host, user = self._registered_target(target)
        if (lab_machine.load_config() or {}).get("adopted_from"):
            raise VMRebootError("Explicitly register VM2; refusing to reboot an adopted NFS server")
        self._reject_local_host(host)
        ok, values, _ = lab_machine.read_values(
            """
            printf 'HOSTNAME=%s\n' "$(hostname -f 2>/dev/null || hostname)"
            printf 'MACHINE_ID=%s\n' "$(cat /etc/machine-id)"
            printf 'BOOT_ID=%s\n' "$(cat /proc/sys/kernel/random/boot_id)"
            """, host=host, user=user, timeout=self.connect_timeout)
        if not ok or not all(values.get(key) for key in ("HOSTNAME", "MACHINE_ID", "BOOT_ID")):
            raise VMRebootError("Cannot verify VM2 identity and initial boot ID")
        self.reboot_registered_vm(target, context=context)
        result = self.wait_for_vm_ready(
            target, expected_hostname=values["HOSTNAME"],
            expected_fingerprint=hashlib.sha256(values["MACHINE_ID"].encode()).hexdigest(),
            previous_boot_id=values["BOOT_ID"])
        if not result["success"]:
            raise VMRebootError(result.get("error", "VM2 did not complete a verified reboot"))
        return result
