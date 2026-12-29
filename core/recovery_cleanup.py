"""
Safe cleanup after post-reboot validation.
"""

from dataclasses import dataclass, field


class CleanupBlockedError(RuntimeError):
    """Raised when cleanup is attempted before post-reboot validation."""


@dataclass
class CleanupResult:
    task_id: str
    success: bool
    state: str
    actions: list = field(default_factory=list)
    errors: list = field(default_factory=list)

    def to_dict(self):
        return {
            "task_id": self.task_id,
            "success": self.success,
            "state": self.state,
            "actions": list(self.actions),
            "errors": list(self.errors),
        }


class RecoveryCleanup:
    """Restore task state only after grading is complete."""

    def cleanup(
        self,
        task,
        context=None,
        post_reboot_validation_complete=False,
        abort=False,
    ):
        if not post_reboot_validation_complete:
            raise CleanupBlockedError(
                "Cleanup blocked until post-reboot validation completes"
            )

        actions = []
        errors = []

        try:
            from core.execution_target import use_execution_target

            with use_execution_target(getattr(task, "execution_target", None)):
                result = task.teardown_environment()
            if isinstance(result, tuple) and result and result[0] is False:
                raise RuntimeError(str(result[1]) if len(result) > 1 else "task cleanup failed")
            if result is False:
                raise RuntimeError("task cleanup failed")
            actions.append("task environment restored")
            if result not in (None, True):
                actions.append(str(result))
        except Exception as exc:
            errors.append(f"task cleanup failed: {exc}")

        if context is not None and not errors:
            try:
                context.clear_recovery_checkpoint()
                actions.append("recovery checkpoint cleared")
            except Exception as exc:
                errors.append(
                    f"recovery checkpoint cleanup failed: {exc}"
                )
        elif context is not None and errors:
            actions.append("recovery checkpoint preserved due to cleanup error")

        state = "aborted_clean" if abort else "completed_clean"
        return CleanupResult(
            task_id=task.id,
            success=not errors,
            state=state,
            actions=actions,
            errors=errors,
        )


def get_recovery_cleanup():
    return RecoveryCleanup()
