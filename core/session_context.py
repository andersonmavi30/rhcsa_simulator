"""
Shared session and progress context for RHCSA simulator modes.

The context stores active-session evidence without replacing ResultsDB.
ResultsDB remains responsible for durable history and SM-2 statistics.
"""

from copy import deepcopy
from datetime import datetime, timezone
import uuid


class SessionContext:
    """
    Common state for Learn, Practice, Adaptive, Exam and Challenge.

    Quick Practice is represented as:
        mode="practice"
        variant="quick_practice"
    """

    SCHEMA_VERSION = 1
    MODES = frozenset(
        {"learn", "practice", "adaptive", "exam", "challenge"}
    )

    def __init__(
        self,
        mode,
        session_id=None,
        vm_id=None,
        variant=None,
    ):
        normalized_mode = str(mode).lower()

        if normalized_mode not in self.MODES:
            raise ValueError(
                f"Unsupported simulator mode: {mode}"
            )

        self.schema_version = self.SCHEMA_VERSION
        self.session_id = session_id or uuid.uuid4().hex
        self.mode = normalized_mode
        self.variant = variant
        self.vm_id = vm_id

        self.started_at = self._now()
        self.finished_at = None

        # Study progression shared across modes.
        self.unlocked_chapters = []
        self.studied_objectives = []
        self.completed_task_ids = []

        # Current task and completed task evidence.
        self.current_task = None
        self.task_history = []

        # 2H.2 recovery state
        self.generated_tasks = []
        self.partial_results = {}
        self.baselines = {}
        self.time_remaining_seconds = None
        self.vm_target = vm_id

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _elapsed_seconds(started_at, finished_at):
        if not started_at or not finished_at:
            return None

        try:
            start = datetime.fromisoformat(started_at)
            finish = datetime.fromisoformat(finished_at)
            return max(0, int((finish - start).total_seconds()))
        except (TypeError, ValueError):
            return None

    def unlock_chapter(self, chapter):
        """Add a chapter to the unlocked study scope."""
        if chapter and chapter not in self.unlocked_chapters:
            self.unlocked_chapters.append(chapter)

    def mark_objective_studied(self, objective):
        """Record that an objective has been studied."""
        if objective and objective not in self.studied_objectives:
            self.studied_objectives.append(objective)

    def start_task(
        self,
        task_id,
        category=None,
        chapter=None,
        objective=None,
        task_source=None,
        vm_id=None,
    ):
        """
        Start collecting evidence for one task.

        A session can have only one active task at a time.
        """
        if self.current_task is not None:
            raise RuntimeError(
                "A task is already active in this session"
            )

        self.current_task = {
            "task_id": task_id,
            "category": category,
            "chapter": chapter,
            "objective": objective,
            "task_source": task_source,
            "vm_id": vm_id or self.vm_id,
            "started_at": self._now(),
            "finished_at": None,
            "elapsed_seconds": None,
            "attempts": 0,
            "hints_used": 0,
            "hint_events": [],
            "attempt_log": [],
            "evidence": {},
            "result": None,
        }

        return deepcopy(self.current_task)

    def record_hint(self, hint_type=None):
        """Record one hint or solution aid used during the active task."""
        if self.current_task is None:
            raise RuntimeError("No active task")

        event = {
            "type": hint_type,
            "at": self._now(),
        }

        self.current_task["hints_used"] += 1
        self.current_task["hint_events"].append(event)

    def record_attempt(
        self,
        passed=False,
        score=None,
        max_score=None,
        elapsed_seconds=None,
    ):
        """Record one validation attempt for the active task."""
        if self.current_task is None:
            raise RuntimeError("No active task")

        now = self._now()

        if elapsed_seconds is None:
            previous_at = self.current_task["started_at"]

            if self.current_task["attempt_log"]:
                previous_at = self.current_task["attempt_log"][-1]["at"]

            elapsed_seconds = self._elapsed_seconds(
                previous_at,
                now,
            )

        attempt = {
            "attempt": self.current_task["attempts"] + 1,
            "passed": bool(passed),
            "score": score,
            "max_score": max_score,
            "elapsed_seconds": elapsed_seconds,
            "at": now,
        }

        self.current_task["attempts"] += 1
        self.current_task["attempt_log"].append(attempt)

        return deepcopy(attempt)

    def record_validation(
        self,
        result,
        reboot_result=None,
        fault_injected=False,
        scenario_type=None,
        commands_executed=None,
    ):
        """Attach validation and laboratory evidence to the active task."""
        if self.current_task is None:
            raise RuntimeError("No active task")

        evidence = {
            "validation": (
                result.to_dict()
                if hasattr(result, "to_dict")
                else result
            ),
            "reboot": (
                reboot_result.to_dict()
                if hasattr(reboot_result, "to_dict")
                else reboot_result
            ),
            "fault_injected": bool(fault_injected),
            "scenario_type": scenario_type,
            "commands_executed": commands_executed or [],
        }

        self.current_task["evidence"] = evidence
        return deepcopy(evidence)

    def finish_task(
        self,
        passed=False,
        score=None,
        max_score=None,
        persistence_passed=None,
        elapsed_seconds=None,
    ):
        """
        Finish the active task and move its evidence to task_history.
        """
        if self.current_task is None:
            raise RuntimeError("No active task")

        finished_at = self._now()
        task = self.current_task
        task["finished_at"] = finished_at

        if elapsed_seconds is None:
            elapsed_seconds = self._elapsed_seconds(
                task["started_at"],
                finished_at,
            )

        task["elapsed_seconds"] = elapsed_seconds
        task["result"] = {
            "passed": bool(passed),
            "score": score,
            "max_score": max_score,
            "persistence_passed": persistence_passed,
        }

        self.task_history.append(deepcopy(task))

        task_id = task.get("task_id")
        if task_id and task_id not in self.completed_task_ids:
            self.completed_task_ids.append(task_id)

        self.current_task = None
        return deepcopy(task)

    def finish_session(self):
        """Mark the session as finished."""
        if self.finished_at is None:
            self.finished_at = self._now()

    def record_generated_task(self, task_id, params=None, vm_target=None):
        """Record a generated task and its parameters without duplicating it."""
        record = {
            "task_id": task_id,
            "params": deepcopy(params or {}),
            "vm_target": vm_target or self.vm_target,
        }

        for existing in self.generated_tasks:
            if existing.get("task_id") == task_id:
                existing.update(record)
                return deepcopy(existing)

        self.generated_tasks.append(record)
        return deepcopy(record)

    def record_partial_result(self, task_id, result):
        """Store the latest partial result for a task."""
        self.partial_results[task_id] = deepcopy(
            result.to_dict() if hasattr(result, "to_dict") else result
        )
        return deepcopy(self.partial_results[task_id])

    def capture_baseline(
        self,
        task_id,
        original=None,
        expected=None,
        validation_commands=None,
        services=None,
        networkmanager_connections=None,
        mounts=None,
        lvm=None,
        swap=None,
        firewall=None,
        selinux=None,
        timers=None,
        vm_target=None,
        validate_after_reboot=None,
    ):
        """Capture the pre-task state and expected post-task state."""
        if validate_after_reboot is None:
            validate_after_reboot = bool(
                self.requires_persistence if hasattr(self, "requires_persistence")
                else True
            )

        baseline = {
            "task_id": task_id,
            "original": deepcopy(original or {}),
            "expected": deepcopy(expected or {}),
            "validation_commands": list(validation_commands or []),
            "services": deepcopy(services or []),
            "networkmanager_connections": deepcopy(
                networkmanager_connections or []
            ),
            "mounts": deepcopy(mounts or []),
            "lvm": deepcopy(lvm or {}),
            "swap": deepcopy(swap or {}),
            "firewall": deepcopy(firewall or {}),
            "selinux": deepcopy(selinux or {}),
            "timers": deepcopy(timers or []),
            "vm_target": vm_target or self.vm_target,
            "validate_after_reboot": bool(validate_after_reboot),
            "captured_at": self._now(),
        }

        self.baselines[task_id] = baseline
        return deepcopy(baseline)

    def capture_task_baseline(
        self,
        task,
        commands=None,
        expected=None,
        vm_target=None,
    ):
        """Execute read-only baseline probes on the task's ExecutionTarget.

        Uses execute_safe() inside use_execution_target(), so remote tasks
        always probe VM2/VM3 and never read VM1's local state.
        """
        from core.execution_target import use_execution_target
        from validators.safe_executor import execute_safe

        target = getattr(task, "execution_target", None)
        resolved_vm = vm_target or getattr(task, "vm_id", None) or self.vm_target
        probe_commands = list(commands or [])
        original = {}

        with use_execution_target(target):
            for cmd in probe_commands:
                key = cmd if isinstance(cmd, str) else " ".join(str(c) for c in cmd)
                res = execute_safe(cmd)
                original[key] = {
                    "returncode": res.returncode,
                    "stdout": res.stdout,
                    "stderr": res.stderr,
                    "success": bool(res.success),
                }

        return self.capture_baseline(
            task_id=task.id,
            original=original,
            expected=expected,
            validation_commands=[
                c if isinstance(c, str) else " ".join(str(x) for x in c)
                for c in probe_commands
            ],
            vm_target=resolved_vm,
            validate_after_reboot=bool(
                getattr(task, "requires_persistence", False)
                or getattr(task, "requires_reboot", False)
            ),
        )

    def set_time_remaining(self, seconds):
        """Store the remaining session time in seconds."""
        self.time_remaining_seconds = (
            None if seconds is None else max(0, int(seconds))
        )

    def save_recovery_checkpoint(self, path=None):
        """Write an atomic JSON checkpoint for post-reboot recovery."""
        import json
        import os
        from pathlib import Path

        target = Path(path or "data/session_recovery") / (
            f"{self.session_id}.json"
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".json.tmp")

        payload = self.to_dict()
        payload["recovery"] = {
            "saved_at": self._now(),
            "generated_tasks": deepcopy(self.generated_tasks),
            "partial_results": deepcopy(self.partial_results),
            "baselines": deepcopy(self.baselines),
            "time_remaining_seconds": self.time_remaining_seconds,
            "vm_target": self.vm_target,
        }

        temporary.write_text(
            json.dumps(payload, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        os.replace(temporary, target)
        return str(target)

    @classmethod
    def load_recovery_checkpoint(cls, session_id, path=None):
        """Load a previously saved recovery checkpoint."""
        import json
        from pathlib import Path

        target = Path(path or "data/session_recovery") / (
            f"{session_id}.json"
        )
        if not target.exists():
            return None

        payload = json.loads(target.read_text(encoding="utf-8"))
        context = cls.from_dict(payload)
        recovery = payload.get("recovery", {})

        context.generated_tasks = deepcopy(
            recovery.get("generated_tasks", [])
        )
        context.partial_results = deepcopy(
            recovery.get("partial_results", {})
        )
        if "baselines" in recovery:
            context.baselines = deepcopy(recovery.get("baselines", {}))
        context.time_remaining_seconds = recovery.get(
            "time_remaining_seconds"
        )
        context.vm_target = recovery.get("vm_target", context.vm_id)
        return context

    def clear_recovery_checkpoint(self, path=None):
        """Delete this session's recovery checkpoint after completion."""
        from pathlib import Path

        target = Path(path or "data/session_recovery") / (
            f"{self.session_id}.json"
        )
        target.unlink(missing_ok=True)

    def to_dict(self):
        """Return a JSON-serializable snapshot of this context."""
        return {
            "schema_version": self.schema_version,
            "session_id": self.session_id,
            "mode": self.mode,
            "variant": self.variant,
            "vm_id": self.vm_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "unlocked_chapters": list(self.unlocked_chapters),
            "studied_objectives": list(self.studied_objectives),
            "completed_task_ids": list(self.completed_task_ids),
            "current_task": deepcopy(self.current_task),
            "task_history": deepcopy(self.task_history),
            "generated_tasks": deepcopy(self.generated_tasks),
            "partial_results": deepcopy(self.partial_results),
            "baselines": deepcopy(self.baselines),
            "time_remaining_seconds": self.time_remaining_seconds,
            "vm_target": self.vm_target,
        }

    @classmethod
    def from_dict(cls, data):
        """Reconstruct a context from a serialized snapshot."""
        if not isinstance(data, dict):
            raise TypeError("Session context must be a dictionary")

        context = cls(
            mode=data.get("mode"),
            session_id=data.get("session_id"),
            vm_id=data.get("vm_id"),
            variant=data.get("variant"),
        )

        context.schema_version = data.get(
            "schema_version",
            cls.SCHEMA_VERSION,
        )
        context.started_at = data.get(
            "started_at",
            context.started_at,
        )
        context.finished_at = data.get("finished_at")
        context.unlocked_chapters = list(
            data.get("unlocked_chapters", [])
        )
        context.studied_objectives = list(
            data.get("studied_objectives", [])
        )
        context.completed_task_ids = list(
            data.get("completed_task_ids", [])
        )
        context.current_task = deepcopy(
            data.get("current_task")
        )
        context.task_history = deepcopy(
            data.get("task_history", [])
        )
        context.generated_tasks = deepcopy(
            data.get("generated_tasks", [])
        )
        context.partial_results = deepcopy(
            data.get("partial_results", {})
        )
        context.baselines = deepcopy(
            data.get("baselines", {})
        )
        context.time_remaining_seconds = data.get(
            "time_remaining_seconds"
        )
        context.vm_target = data.get("vm_target", context.vm_id)

        return context
