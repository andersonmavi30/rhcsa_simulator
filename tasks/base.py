"""
Base task class for all RHCSA EX200 v10 exam tasks.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional
import logging

from config import settings


logger = logging.getLogger(__name__)


class BaseTask(ABC):
    """
    Abstract base class for all RHCSA exam tasks.

    All task categories must inherit from this class and implement
    the generate() and validate() methods.
    """

    # Number of whole practice disks this task consumes (0 = none). The exam
    # generator caps the number of disk tasks to the size of the device pool and
    # hands each one a distinct device so they never collide on the same disk.
    disk_slots = 0

    # True if this task establishes a negative precondition at exam start so
    # the candidate must actually do the work.
    has_setup = False

    # Packages this task's fault injection or scenario needs.
    required_packages = []

    # Exam versions this task is in scope for. None means both versions.
    exam_versions = None

    # True for tasks performed on the linked second lab machine.
    requires_lab_machine = False

    # True for tasks that mount or automount from a real NFS server.
    requires_nfs_server = False

    # Logical target role: "controller" (VM1), "practice_vm" (VM2), or
    # "rescue_vm" (VM3). When None, resolves from requires_nfs_server and
    # configured lab hosts.
    execution_role = None

    # Mode and provenance metadata.
    #
    # exam_eligible:
    #   The task may appear in Practice, Adaptive and Exam.
    #
    # challenge_only:
    #   The task may appear only in Challenge.
    #
    # task_source:
    #   Educational or functional origin of the task.
    #
    # chapter:
    #   Book or study chapter associated with the task.
    #
    # objective:
    #   RHCSA objective associated with the task.
    #
    # These are class attributes so individual task classes can override them
    # without changing every task constructor.
    exam_eligible = True
    challenge_only = False
    task_source = "official_rhcsa"
    chapter = None
    objective = None

    def __init__(self, id, category, difficulty, points):
        self.id = id
        self.category = category
        self.difficulty = difficulty
        self.points = points

        from core.execution_target import local_target

        self.vm_id = "vm1"
        self.execution_target = local_target()

        self.description = ""
        self.hints = []
        self.params = {}

        # v4.0.0 additions
        self.exam_domain = settings.CATEGORY_TO_DOMAIN.get(category, 0)

        # Populate official study metadata from the category mapping when a
        # task does not provide a more specific override.
        if self.chapter is None or self.objective is None:
            from config.study_mapping import (
                get_chapters_for_category,
                get_objectives_for_category,
            )

            chapters = get_chapters_for_category(category)
            objectives = get_objectives_for_category(category)

            if self.chapter is None and chapters:
                self.chapter = chapters[0]

            if self.objective is None and objectives:
                self.objective = objectives[0]

        self.requires_persistence = False
        self.persistence_checks = []
        self.exam_tips = [
            "Verify the requested configuration and confirm the final state "
            "with an appropriate command."
        ]
        self.prerequisites = []
        self.tags = []
        self.task_order = None
        self.requires_reboot = False

   
    def set_execution_target(self, target, vm_id=None):
        """Assign the machine where this task must operate."""
        self.execution_target = target
        if vm_id is not None:
            self.vm_id = vm_id
        return self

    def execute_command(self, command, timeout=None):
        """Execute one command on this task's assigned target."""
        return self.execution_target.run(command, timeout=timeout)

    def execute_script(self, script, timeout=None):
        """Execute a shell script on this task's assigned target."""
        return self.execution_target.run_script(script, timeout=timeout)

    def safe_command(self, command, timeout=None):
        """Execute a read-only validated command on this task's assigned target."""
        return self.execution_target.safe_command(command, timeout=timeout)

    def get_execution_role(self):
        """Return the logical target role: controller, practice_vm, or rescue_vm."""
        explicit = getattr(self, "execution_role", None)
        if explicit in ("controller", "practice_vm", "rescue_vm"):
            return explicit
        if getattr(self, "requires_nfs_server", False):
            return "rescue_vm"
        return "practice_vm"

    def resolve_target_resources(self):
        """Resolve target-specific resources such as practice disks."""
        if self.category == "networking":
            from tasks.networking import PRACTICE_INTERFACE, PRACTICE_CONNECTION, _ensure_practice_interface
            if (getattr(self, "interface", None) == PRACTICE_INTERFACE
                    or getattr(self, "connection_name", None) == PRACTICE_CONNECTION):
                _ensure_practice_interface()
        if not self.execution_target.is_remote or not self.disk_slots:
            return self
        from core.execution_target import get_free_practice_disk
        disk = get_free_practice_disk()
        if not disk:
            raise RuntimeError("No authorized blank practice disk on VM2; configure the remote disk pool")
        if self.category == "partitioning":
            from utils.helpers import partition_device
            old = self.params["device"]
            number = self.params.get("part_num", 1)
            old_part = partition_device(old, number)
            new_part = partition_device(disk, number)
            self.params["device"] = disk
            replace = lambda value: value.replace(old_part, new_part).replace(old, disk)
        elif hasattr(self, "pv_devices"):
            old = self.pv_devices[0]
            self.pv_devices = [disk]
            replace = lambda value: value.replace(old, disk)
        elif hasattr(self, "device"):
            old = self.device
            self.device = disk
            replace = lambda value: value.replace(old, disk) if old else value
        else:
            raise RuntimeError("Task has no supported remote disk binding")
        self.description = replace(self.description)
        self.hints = [replace(hint) for hint in self.hints]
        return self

    def check_local_storage_binding(self):
        """Never show or operate on an unapproved local real block device."""
        if self.execution_target.is_remote or not self.disk_slots:
            return
        from core.execution_target import verify_allocated_disk
        if hasattr(self, "base_device"):
            devices = [self.base_device, self.new_device]
        elif hasattr(self, "pv_devices"):
            devices = self.pv_devices
        elif hasattr(self, "loop_device"):
            devices = [self.loop_device]
        elif hasattr(self, "pv_dev"):
            devices = [self.pv_dev]
        else:
            devices = [self.params.get("device") or getattr(self, "device", None)]
        if not devices or not all(verify_allocated_disk(device) for device in devices):
            raise RuntimeError("No authorized local practice disk. Configure lab disks in Setup first.")

    def recovery_parameters(self):
        """Checkpoint the actual assigned storage/NFS resources, not VM1 placeholders."""
        params = dict(self.params)
        if self.category in ("lvm", "filesystems", "partitioning", "swap", "network_storage"):
            for key in ("device", "pv_dev", "pv_devices", "base_device", "new_device",
                        "loop_device", "vg_name", "lv_name", "lv_size_mb", "size_mb",
                        "expected_size_mb", "fstype", "mount_point", "options", "swap_file",
                        "nfs_server", "nfs_export", "home_export", "autofs_mount", "map_name", "map_type",
                        "pe_mib", "extents", "swappiness"):
                value = getattr(self, key, None)
                if value is not None:
                    params[key] = value
            params["disk_identities"] = dict(self.execution_target.disk_identities)
        return params

    def generate(self, **params):
        """Generate task with randomized parameters. Returns self."""
        pass

    @abstractmethod
    def validate(self):
        """Validate task completion. Returns ValidationResult."""
        pass

    def provision_devices(self):
        """Re-bind this task to freshly allocated practice devices."""
        if self.disk_slots:
            self.generate()

    def setup_environment(self):
        """Establish the negative precondition for this task at exam start."""
        return True, "no setup needed"

    def teardown_environment(self):
        """Restore whatever setup_environment() changed."""
        from tasks import env_setup
        return env_setup.restore_and_clear(self.id)

    def validate_persistence(self):
        """
        Validate that task results survive a reboot.
        """
        return self.validate()

    def get_persistence_contract(
        self,
        session_id=None,
        expected_state=None,
        score_before_reboot=None,
        setup_state=None,
        fault_state=None,
        device=None,
        vm_target=None,
    ):
        """Return the formal persistence contract for this task.

        This method only returns metadata; it does not reboot or modify state.
        """
        if self.requires_reboot:
            persistence_class = "persistent_with_reboot"
        elif self.requires_persistence:
            persistence_class = "persistent_without_reboot"
        else:
            persistence_class = "runtime_only"

        if self.requires_lab_machine or self.requires_nfs_server:
            persistence_class = "remote"

        return {
            "task_id": self.id,
            "session_id": session_id,
            "persistence_class": persistence_class,
            "requires_persistence": bool(self.requires_persistence),
            "requires_reboot": bool(self.requires_reboot),
            "runtime_validator": "validate",
            "post_reboot_validator": "validate_persistence",
            "persistence_checks": list(self.persistence_checks),
            "expected_state": expected_state,
            "score_before_reboot": score_before_reboot,
            "setup_state": setup_state,
            "fault_state": fault_state,
            "device": device,
            "vm_target": vm_target,
            "disk_slots": self.disk_slots,
            "requires_lab_machine": bool(self.requires_lab_machine),
            "requires_nfs_server": bool(self.requires_nfs_server),
            "required_packages": list(self.required_packages),
        }

    def get_description(self):
        return self.description

    def get_hints(self):
        return self.hints

    def get_category_display_name(self):
        from utils.formatters import format_category_name
        return format_category_name(self.category)

    def get_difficulty_display(self):
        from utils.formatters import format_difficulty
        return format_difficulty(self.difficulty)

    def get_domain_display(self):
        return settings.EXAM_DOMAINS.get(self.exam_domain, "Unknown")

    def to_dict(self):
        return {
            "id": self.id,
            "category": self.category,
            "difficulty": self.difficulty,
            "points": self.points,
            "description": self.description,
            "hints": self.hints,
            "exam_domain": self.exam_domain,
            "requires_persistence": self.requires_persistence,
            "requires_reboot": self.requires_reboot,
            "persistence_checks": list(self.persistence_checks),
            "persistence_contract": self.get_persistence_contract(),
            "tags": self.tags,
            "exam_tips": self.exam_tips,
            "exam_eligible": getattr(self, "exam_eligible", True),
            "challenge_only": getattr(self, "challenge_only", False),
            "task_source": getattr(self, "task_source", "official_rhcsa"),
            "chapter": getattr(self, "chapter", None),
            "objective": getattr(self, "objective", None),
        }

    def __repr__(self):
        return (
            f"<Task {self.id}: {self.category} "
            f"({self.difficulty}, {self.points}pts, D{self.exam_domain})>"
        )


class SimpleTask(BaseTask):
    """Non-abstract implementation for quick task creation."""

    def __init__(
        self,
        id,
        category,
        difficulty,
        points,
        description="",
        validation_func=None,
    ):
        super().__init__(id, category, difficulty, points)
        self.description = description
        self._validation_func = validation_func

    def generate(self, **params):
        return self

    def validate(self):
        if self._validation_func:
            return self._validation_func()

        from core.validator import ValidationResult

        return ValidationResult(
            task_id=self.id,
            passed=False,
            score=0,
            max_score=self.points,
            error_message="No validation function provided",
        )
