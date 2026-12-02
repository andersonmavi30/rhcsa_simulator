"""
Original Challenge scenarios for RHCSA Simulator.

These tasks are intentionally excluded from Practice, Adaptive and Exam.
"""

from tasks.base import BaseTask
from tasks.registry import TaskRegistry
from core.validator import ValidationCheck, ValidationResult
from validators.safe_executor import execute_safe


@TaskRegistry.register("services")
class ChallengeServiceRecoveryTask(BaseTask):
    """Recover a web service and make the fix persistent."""

    challenge_only = True
    exam_eligible = False
    task_source = "original_challenge"
    objective = "service_management_and_persistence"

    def __init__(self):
        super().__init__(
            id="challenge_services_recovery_001",
            category="services",
            difficulty="challenge",
            points=15,
        )
        self.service_name = "httpd"
        self.tags = [
            "challenge_only",
            "troubleshooting",
            "systemd",
            "persistence",
        ]
        self.requires_persistence = True
        self.exam_tips = [
            "A service can be active now and still fail the next reboot.",
            "Check both runtime state and boot-time enablement.",
        ]

    def generate(self, **params):
        self.service_name = params.get("service", "httpd")
        self.description = (
            f"A web service named '{self.service_name}' is required by an "
            "internal application. Diagnose its current state, restore it "
            "if necessary, and leave it configured to start automatically "
            "after reboot. Verify both runtime availability and persistence."
        )
        self.hints = [
            f"systemctl status {self.service_name}",
            f"systemctl enable --now {self.service_name}",
            f"systemctl is-active {self.service_name}",
            f"systemctl is-enabled {self.service_name}",
        ]
        return self

    def validate(self):
        checks = []
        score = 0

        active = execute_safe(
            ["systemctl", "is-active", self.service_name]
        )
        active_ok = active.success and active.stdout.strip() == "active"
        checks.append(
            ValidationCheck(
                name="service_active",
                passed=active_ok,
                points=7 if active_ok else 0,
                max_points=7,
                message=(
                    f"{self.service_name} is active"
                    if active_ok
                    else f"{self.service_name} is not active"
                ),
            )
        )
        score += 7 if active_ok else 0

        enabled = execute_safe(
            ["systemctl", "is-enabled", self.service_name]
        )
        enabled_ok = enabled.success and enabled.stdout.strip() == "enabled"
        checks.append(
            ValidationCheck(
                name="service_enabled",
                passed=enabled_ok,
                points=8 if enabled_ok else 0,
                max_points=8,
                message=(
                    f"{self.service_name} is enabled at boot"
                    if enabled_ok
                    else f"{self.service_name} is not enabled at boot"
                ),
            )
        )
        score += 8 if enabled_ok else 0

        return ValidationResult(
            self.id,
            score >= 12,
            score,
            self.points,
            checks,
        )


@TaskRegistry.register("permissions")
class ChallengeSharedDirectoryTask(BaseTask):
    """Create a collaboration directory with set-GID permissions."""

    challenge_only = True
    exam_eligible = False
    task_source = "original_challenge"
    objective = "permissions_and_collaboration"

    def __init__(self):
        super().__init__(
            id="challenge_permissions_shared_001",
            category="permissions",
            difficulty="challenge",
            points=15,
        )
        self.path = "/srv/rhcsa-shared"
        self.tags = [
            "challenge_only",
            "permissions",
            "setgid",
            "collaboration",
        ]
        self.exam_tips = [
            "The set-GID bit keeps new files in the directory group.",
            "Verify numeric mode and ownership instead of relying only on ls output.",
        ]

    def generate(self, **params):
        self.path = params.get("path", "/srv/rhcsa-shared")
        self.description = (
            f"Prepare '{self.path}' as a shared collaboration directory. "
            "It must be owned by root:root, use mode 2770, and preserve "
            "the group on files created inside it."
        )
        self.hints = [
            f"mkdir -p {self.path}",
            f"chown root:root {self.path}",
            f"chmod 2770 {self.path}",
            f"stat -c '%U:%G:%a' {self.path}",
        ]
        return self

    def validate(self):
        result = execute_safe(
            ["stat", "-c", "%U:%G:%a", self.path]
        )
        actual = result.stdout.strip()
        expected = "root:root:2770"
        passed = result.success and actual == expected

        check = ValidationCheck(
            name="shared_directory",
            passed=passed,
            points=self.points if passed else 0,
            max_points=self.points,
            message=(
                f"{self.path} has the required owner, group, and mode"
                if passed
                else f"Expected {expected}, got {actual or 'missing'}"
            ),
        )
        return ValidationResult(
            self.id,
            passed,
            self.points if passed else 0,
            self.points,
            [check],
        )
