"""
Independent post-reboot validation stage.
"""

from dataclasses import dataclass, field


@dataclass
class PostRebootValidation:
    task_id: str
    runtime_passed: bool
    persistent_passed: bool = False
    status: str = "configuration_lost"
    message: str = ""
    runtime_score: int = 0
    persistent_score: int = 0
    max_runtime_score: int = 0
    max_persistent_score: int = 0
    checks: list = field(default_factory=list)

    @property
    def passed(self):
        return (
            self.runtime_passed
            and self.persistent_passed
            and self.status == "pass"
        )

    @property
    def score(self):
        return self.runtime_score + self.persistent_score

    @property
    def max_score(self):
        return self.max_runtime_score + self.max_persistent_score

    def to_dict(self):
        return {
            "task_id": self.task_id,
            "runtime_passed": self.runtime_passed,
            "persistent_passed": self.persistent_passed,
            "status": self.status,
            "message": self.message,
            "runtime_score": self.runtime_score,
            "persistent_score": self.persistent_score,
            "max_runtime_score": self.max_runtime_score,
            "max_persistent_score": self.max_persistent_score,
            "score": self.score,
            "max_score": self.max_score,
            "passed": self.passed,
            "checks": list(self.checks),
        }


class PostRebootValidator:
    """Runs the second, independent persistence validation stage."""

    def validate(
        self,
        task,
        runtime_result,
        baseline=None,
        vm_ready=True,
    ):
        baseline = baseline or {}
        task_id = task.id
        max_points = int(getattr(task, "points", 0))
        runtime_passed = bool(
            getattr(runtime_result, "passed", runtime_result)
        )
        runtime_score = int(
            getattr(runtime_result, "score", max_points if runtime_passed else 0)
            or 0
        )

        if not vm_ready:
            return PostRebootValidation(
                task_id=task_id,
                runtime_passed=runtime_passed,
                status="vm_unavailable",
                message="VM no disponible después del reinicio.",
                runtime_score=runtime_score,
                max_runtime_score=max_points,
            )

        try:
            from core.execution_target import use_execution_target

            target = getattr(task, "execution_target", None)
            if getattr(target, "is_remote", False) is True:
                target.validation_error = None
            with use_execution_target(target):
                post_result = task.validate_persistence()
            if getattr(target, "is_remote", False) is True and getattr(target, "validation_error", None):
                raise ConnectionError(target.validation_error)
        except Exception as exc:
            err_text = str(exc).lower()
            is_connectivity = isinstance(
                exc,
                (ConnectionError, TimeoutError),
            ) or any(
                token in err_text
                for token in (
                    "unreachable",
                    "timed out",
                    "connection refused",
                    "ssh",
                    "no route to host",
                )
            )
            return PostRebootValidation(
                task_id=task_id,
                runtime_passed=runtime_passed,
                status="vm_unavailable" if is_connectivity else "configuration_lost",
                message=(
                    f"VM no disponible durante validación post-reboot: {exc}"
                    if is_connectivity
                    else f"Error en validación post-reboot: {exc}"
                ),
                runtime_score=runtime_score,
                max_runtime_score=max_points,
            )

        persistent_passed = bool(getattr(post_result, "passed", False))
        persistent_score = int(
            getattr(post_result, "score", 0) or 0
        )
        checks = [
            {
                "name": "runtime",
                "passed": runtime_passed,
                "message": (
                    "Runtime: PASS"
                    if runtime_passed
                    else "Runtime: FAIL"
                ),
            },
            {
                "name": "persistent_configuration",
                "passed": persistent_passed,
                "message": (
                    "After reboot: PASS"
                    if persistent_passed
                    else "After reboot: FAIL"
                ),
            },
        ]

        if persistent_passed:
            status = "pass"
            message = "Runtime: PASS; Persistent configuration: PASS"
        elif baseline.get("services"):
            status = "service_not_started"
            message = "El servicio esperado no inició después del reinicio."
        elif runtime_passed:
            status = "configuration_lost"
            message = "La configuración funcionaba en runtime, pero se perdió."
        else:
            status = "runtime_failed"
            message = "La configuración no pasó en runtime ni después del reinicio."

        return PostRebootValidation(
            task_id=task_id,
            runtime_passed=runtime_passed,
            persistent_passed=persistent_passed,
            status=status,
            message=message,
            runtime_score=runtime_score,
            persistent_score=persistent_score,
            max_runtime_score=max_points,
            max_persistent_score=max_points,
            checks=checks,
        )


def get_post_reboot_validator():
    return PostRebootValidator()
