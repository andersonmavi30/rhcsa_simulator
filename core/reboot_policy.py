"""
Reboot policy for the five simulator modes.
"""


class RebootPolicyError(RuntimeError):
    """Raised when a mode attempts an unauthorized reboot operation."""


class RebootPolicy:
    MODES = {"learn", "practice", "adaptive", "exam", "challenge"}

    def __init__(self, mode):
        self.mode = str(mode).lower()

        if self.mode not in self.MODES:
            raise RebootPolicyError(f"Unsupported mode: {mode}")

    def allows_real_reboot(self, authorized_lab_vm=False):
        if self.mode == "learn":
            return False

        if self.mode == "practice":
            return bool(authorized_lab_vm)

        return False

    def require_reboot_target(self, target=None):
        if self.mode == "learn":
            raise RebootPolicyError(
                "Learn mode never reboots machines"
            )

        if self.mode == "practice" and not target:
            raise RebootPolicyError(
                "Practice reboot requires an authorized VM target"
            )

        if self.mode in {"adaptive", "exam"} and not target:
            raise RebootPolicyError(
                f"{self.mode.capitalize()} reboot requires a VM target"
            )

        return True

    def should_validate_persistence(self):
        return self.mode in {"practice", "adaptive", "exam"}

    def should_validate_at_end(self):
        return self.mode == "exam"

    def preserves_post_reboot_result(self):
        return self.mode in {"adaptive", "exam"}

    def challenge_isolated(self):
        return self.mode == "challenge"

    def learn_is_non_destructive(self):
        return self.mode == "learn"

    def describe(self):
        return {
            "mode": self.mode,
            "real_reboot_allowed": self.allows_real_reboot(),
            "requires_authorized_vm": self.mode in {
                "practice",
                "adaptive",
                "exam",
            },
            "validate_persistence": self.should_validate_persistence(),
            "validate_at_end": self.should_validate_at_end(),
            "preserve_post_reboot_result": (
                self.preserves_post_reboot_result()
            ),
            "challenge_isolated": self.challenge_isolated(),
            "learn_non_destructive": self.learn_is_non_destructive(),
        }


def get_reboot_policy(mode):
    return RebootPolicy(mode)
