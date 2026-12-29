"""
Practice mode for RHCSA Simulator v4.0.0

Features:
- ResultsDB tracking with SM-2 updates
- Exam tips display after task completion
- Domain info alongside category
- Retry with solution hints
- SessionContext evidence for attempts, hints and task completion
"""

import io
import logging
from contextlib import redirect_stdout

from tasks.registry import TaskRegistry
from core.validator import get_validator
from core.results_db import get_results_db
from core.session_context import SessionContext
from core import task_env
from utils import formatters as fmt
from utils.helpers import confirm_action
from config import settings


logger = logging.getLogger(__name__)


class PracticeSession:
    """Practice mode session with ResultsDB and SessionContext tracking."""

    def __init__(self, gui_port=None, gui_bind="0.0.0.0", context=None,
                 variant=None):
        self.category = None
        self.difficulty = None
        self.task_count = settings.DEFAULT_PRACTICE_TASKS
        self.skip_reboot = False

        # Task panel — same window every other mode uses, on by default;
        # None (--no-gui) falls back to the terminal only.
        self.gui_port = gui_port
        self.gui_bind = gui_bind

        self.tasks = []
        self.panel = None

        # Quick Practice can provide variant="quick_practice" later while
        # sharing this same PracticeSession implementation.
        self.context = context or SessionContext(
            mode="practice",
            variant=variant,
        )

    def start(self):
        """Start practice session."""
        TaskRegistry.initialize()

        # Honor a pre-selected category/difficulty (e.g. from --practice CAT);
        # only prompt for what has not already been set.
        if not self.category:
            self.category = self._select_category()
        if not self.category:
            return

        if not self.difficulty:
            self.difficulty = self._select_difficulty()

        self.skip_reboot = self._select_reboot_filter()

        from utils.helpers import select_task_count

        print()
        self.task_count = select_task_count(default=self.task_count)

        tasks = TaskRegistry.get_practice_tasks(
            self.category,
            self.difficulty,
            self.task_count,
            skip_reboot=self.skip_reboot,
        )

        if not tasks:
            print(
                fmt.error(
                    f"No tasks available for {self.category} "
                    "with current filters"
                )
            )
            return

        label = " [no-reboot mode]" if self.skip_reboot else ""

        # Preview tasks before setting anything up — let user reshuffle if needed.
        while True:
            buf = io.StringIO()

            with redirect_stdout(buf):
                print(
                    fmt.bold(
                        f"\nTask Preview — {len(tasks)}-task session{label}"
                    )
                )
                print("=" * 60)

                for i, task in enumerate(tasks, 1):
                    needs_setup = getattr(
                        task,
                        "has_fault_injection",
                        False,
                    )
                    setup_tag = (
                        fmt.dim("  [auto-setup]")
                        if needs_setup
                        else ""
                    )
                    from core import lab_machine
                    preview = task.description.splitlines()[0][:55]
                    if getattr(task, "disk_slots", 0) and lab_machine.get_host():
                        preview = f"{task.category}: VM2 disk assigned at runtime"
                    print(
                        f"  {i:2d}. "
                        f"{fmt.bold(preview)}"
                        f"  ({task.points}pts){setup_tag}"
                    )

                print()
                print("S - Start session  R - Reshuffle tasks  Q - Back to menu")

            fmt.page_output(buf.getvalue())

            choice = input("Choice [S]: ").strip().lower() or "s"

            if choice == "q":
                return

            if choice == "r":
                tasks = TaskRegistry.get_practice_tasks(
                    self.category,
                    self.difficulty,
                    self.task_count,
                    skip_reboot=self.skip_reboot,
                )

                if not tasks:
                    print(fmt.error("No tasks available."))
                    return

                continue

            break

        print(fmt.info("\nStarting session…"))

        self.tasks = tasks

        from core import task_gui

        self.panel = task_gui.open_panel(
            self.tasks,
            self.gui_port,
            self.gui_bind,
        )

        # Reset the box to a clean, practice-ready state.
        print(fmt.dim("Preparing a clean practice environment..."))
        task_env.prepare_session(tasks)

        try:
            for i, task in enumerate(tasks, 1):
                self._run_practice_task(task, i, len(tasks))

            print(fmt.success("\nPractice session complete!"))

        except StopIteration:
            print(fmt.info("\nPractice session ended early."))

        finally:
            # However the session ends — finished, quit, or Ctrl-C — leave a
            # clean box and close the active session context.
            task_env.session_teardown(tasks)

            if self.context.current_task is not None:
                self.context.finish_task(passed=False)

            self.context.finish_session()
            get_results_db().save_session_context(self.context)
            task_gui.close_panel(self.panel)
            self.panel = None

    def _select_category(self):
        """Select practice category."""
        fmt.clear_screen()
        fmt.print_header("PRACTICE MODE - Select Category")

        categories = TaskRegistry.categories_in_scope()

        if not categories:
            print(fmt.error("No task categories available"))
            return None

        for i, cat in enumerate(sorted(categories), 1):
            count = sum(TaskRegistry.in_scope(c) and TaskRegistry._mode_allows(c, "practice")
                        for c in TaskRegistry.get_tasks_by_category(cat))
            domain = settings.CATEGORY_TO_DOMAIN.get(cat, "?")
            label = f"{fmt.format_category_name(cat)} [D{domain}]"
            fmt.print_menu_option(i, label, f"{count} tasks")

        fmt.print_menu_option("Q", "Quit", "Return to main menu")

        while True:
            choice = input("\nSelect category (number or Q): ").strip()

            if choice.lower() == "q":
                return None

            try:
                idx = int(choice) - 1

                if 0 <= idx < len(categories):
                    return sorted(categories)[idx]

                print(fmt.error("Invalid selection"))

            except ValueError:
                print(fmt.error("Please enter a number or Q"))

    def _select_difficulty(self):
        """Select difficulty level."""
        print()
        print(fmt.bold("Select Difficulty:"))
        fmt.print_menu_option(1, "Easy", "Simpler tasks")
        fmt.print_menu_option(
            2,
            "Exam",
            "Exam-level difficulty (recommended)",
        )
        fmt.print_menu_option(3, "Hard", "Challenging tasks")

        while True:
            choice = input("\nSelect difficulty [2]: ").strip() or "2"

            if choice == "1":
                return "easy"
            if choice == "2":
                return "exam"
            if choice == "3":
                return "hard"

            print(fmt.error("Invalid selection"))

    def _select_reboot_filter(self):
        """Ask whether to exclude tasks that require rebooting the system."""
        print()
        print(fmt.bold("Reboot-required tasks:"))
        fmt.print_menu_option(
            1,
            "Include all tasks",
            "Including tasks that require a system reboot "
            "(recommended for full exam prep)",
        )
        fmt.print_menu_option(
            2,
            "Skip reboot tasks",
            "Exclude tasks that require rebooting — safe for a live "
            "system you're actively using",
        )

        while True:
            choice = input("\nSelect [1]: ").strip() or "1"

            if choice == "1":
                return False
            if choice == "2":
                return True

            print(fmt.error("Invalid selection"))

    def _start_context_task(self, task):
        """Start SessionContext evidence collection for one task."""
        vm_id = getattr(task, "vm_id", None)
        self.context.start_task(
            task_id=task.id,
            category=getattr(task, "category", None),
            chapter=getattr(task, "chapter", None),
            objective=getattr(task, "objective", None),
            task_source=getattr(task, "task_source", None),
            vm_id=vm_id,
        )
        self.context.record_generated_task(
            task.id,
            task.recovery_parameters() if hasattr(task, "recovery_parameters") else getattr(task, "params", {}),
            vm_target=vm_id,
        )
        self.context.save_recovery_checkpoint()
        contract = (
            task.get_persistence_contract(vm_target=vm_id)
            if hasattr(task, "get_persistence_contract")
            else {}
        )
        self.context.capture_baseline(
            task_id=task.id,
            expected=contract.get("expected_state"),
            validation_commands=contract.get(
                "persistence_checks",
                [],
            ),
            vm_target=getattr(task, "vm_id", None),
        )
        self.context.save_recovery_checkpoint()

    def _run_practice_task(self, task, current, total):
        """Run a single practice task with ResultsDB tracking."""
        import time

        attempt = 1
        db = get_results_db()
        final_result = None
        persistence_passed = None

        # Change the system for this task before the candidate works on it.
        fmt.clear_screen()
        print(fmt.bold("Preparing task environment..."))
        state = task_env.setup_task(task)
        if isinstance(state, dict) and state.get("unavailable"):
            raise StopIteration

        self._start_context_task(task)

        print()
        time.sleep(1)

        stop_requested = False

        while True:
            fmt.clear_screen()

            # Build the task display into a buffer so we can page it.
            buf = io.StringIO()

            with redirect_stdout(buf):
                mode_label = self.context.mode.capitalize()
                print(
                    f"{mode_label} Task {current}/{total}"
                    + (f" (Attempt {attempt})" if attempt > 1 else "")
                )
                print("=" * 60)
                print()

                print(fmt.bold("Task:"))
                print(task.description)
                print()

                print(
                    fmt.bold(
                        f"Category: {fmt.format_category_name(task.category)}"
                    )
                )

                domain = getattr(task, "exam_domain", 0)
                domain_name = settings.EXAM_DOMAINS.get(domain, "")

                if domain_name:
                    print(fmt.bold(f"Domain: {domain} - {domain_name}"))

                print(fmt.bold(f"Points: {task.points}"))
                print(
                    fmt.bold(
                        f"Difficulty: {fmt.format_difficulty(task.difficulty)}"
                    )
                )

                persistence = getattr(
                    task,
                    "requires_persistence",
                    False,
                )
                if persistence:
                    print(
                        fmt.info(
                            "  Requires persistence (survives reboot)"
                        )
                    )

                print()

                if task.hints:
                    print(fmt.bold("Hints:"))

                    for i, hint in enumerate(task.hints, 1):
                        print(f"  {i}. {hint}")

                    print()

            fmt.page_output(buf.getvalue())

            if task.hints:
                self.context.record_hint("task_hints_displayed")

            input(
                "Complete this task on your system, "
                "then press Enter to validate..."
            )

            validator = get_validator()
            result = validator.validate_task(task)
            self.context.record_validation(
                result,
                fault_injected=getattr(task, "has_fault_injection", False),
                scenario_type=(
                    "challenge"
                    if self.context.mode == "challenge"
                    else (
                        "troubleshooting"
                        if getattr(task, "has_fault_injection", False)
                        else None
                    )
                ),
            )
            final_result = result
            persistence_passed = None
            target = getattr(task, "execution_target", None)
            if (result.passed and getattr(task, "requires_persistence", False)
                    and target is not None and target.is_remote is True
                    and task.vm_id == "vm2" and self.context.mode == "practice"
                    and not self.skip_reboot):
                if confirm_action(f"Reboot registered practice VM2 ({target.host}) to verify persistence?",
                                  default=False):
                    from core.vm_reboot import VMRebootController, VMRebootError
                    from core.reboot_engine import get_reboot_engine
                    from core.execution_target import use_execution_target
                    engine = get_reboot_engine()
                    with use_execution_target(target):
                        boot_ok, blockers = engine._check_boot_critical()
                    strict_fstab = target.safe_command(["findmnt", "--verify", "--tab-file", "/etc/fstab"])
                    default_target = target.safe_command(["systemctl", "get-default"])
                    if not default_target.success or default_target.stdout.strip() not in ("multi-user.target", "graphical.target"):
                        boot_ok = False
                        blockers.append("Default target would not start the SSH management service")
                    if not boot_ok or not strict_fstab.success:
                        print(fmt.error("Reboot refused: " + "; ".join(blockers or ["fstab verification failed"])))
                        persistence_passed = False
                    else:
                        ready = False
                        try:
                            VMRebootController().reboot_verified_vm(
                                {"host": target.host, "user": target.user}, context=self.context)
                            ready = True
                        except VMRebootError as exc:
                            print(fmt.error(str(exc)))
                        post = engine.validate_post_reboot(
                            task, result, self.context.baselines.get(task.id), vm_ready=ready)
                        persistence_passed = post.passed
                        self.context.record_validation(result, reboot_result=post)
                        self.context.record_partial_result(task.id, post)
                        self.context.save_recovery_checkpoint()
                        print(fmt.info(post.message))
                        if not ready:
                            # Preserve the record and stop before touching the unreachable VM.
                            task._cleanup_deferred = True
                            raise StopIteration
                    if persistence_passed is False:
                        from core.validator import ValidationResult, ValidationCheck
                        result = ValidationResult(result.task_id, False, result.score, result.max_score,
                            result.checks + [ValidationCheck("post_reboot", False, 0,
                                "Persistence not verified after a real reboot")])
                        final_result = result

            self.context.record_attempt(
                passed=result.passed,
                score=result.score,
                max_score=result.max_score,
            )

            # Build result and exam tips into a buffer, then page it.
            rbuf = io.StringIO()

            with redirect_stdout(rbuf):
                print()
                print(fmt.bold("Validation Results:"))
                print("=" * 60)

                for check in result.checks:
                    fmt.print_check_result(
                        check.name,
                        check.passed,
                        check.message,
                        check.points,
                        check.max_points,
                    )

                    if not check.passed:
                        self._show_fix_suggestion(check, task)

                print("=" * 60)
                fmt.print_result_summary(
                    result.passed,
                    result.score,
                    result.max_score,
                    result.percentage,
                )

                exam_tips = getattr(task, "exam_tips", [])

                if exam_tips:
                    print()
                    print(fmt.bold("Exam Tips:"))

                    for tip in exam_tips:
                        print(f"  * {tip}")

            fmt.page_output(rbuf.getvalue())

            # Save to ResultsDB; this triggers the SM-2 update.
            db.save_practice_attempt(
                task_id=task.id,
                category=task.category,
                difficulty=task.difficulty,
                domain=getattr(task, "exam_domain", 0),
                score=result.score,
                max_score=result.max_score,
                passed=result.passed,
                persistence_passed=persistence_passed,
                mode=self.context.mode,
            )

            if not result.passed:
                print()
                print(fmt.bold("Options:"))
                print("  R - Retry this task")
                print("  S - Show solution hints")
                print("  C - Continue to next task")
                print("  B - Flag this task as bad (mark for removal)")
                print("  Q - Quit practice session")
                print()

                choice = input("Select option [R]: ").strip().lower() or "r"

                if choice == "r":
                    attempt += 1
                    continue

                if choice == "s":
                    self.context.record_hint("solution_hints")
                    self._show_solution(task)
                    retry = confirm_action("Try again?", default=True)

                    if retry:
                        attempt += 1
                        continue

                    break

                if choice == "b":
                    from core import task_flags

                    reason = input("Why is it bad? (optional): ").strip()
                    task_flags.flag(task.id, reason)
                    print(
                        fmt.success(
                            f"Flagged '{task.id}' — it won't be "
                            "offered again (unflag in Setup → Task "
                            "Statistics)."
                        )
                    )
                    break

                if choice == "q":
                    stop_requested = True
                    break

                break

            print(fmt.success("\nGreat job!"))

            if (
                input(
                    "Press Enter to continue (or 'b' to flag this task "
                    "as bad): "
                )
                .strip()
                .lower()
                == "b"
            ):
                from core import task_flags

                reason = input("Why is it bad? (optional): ").strip()
                task_flags.flag(task.id, reason)
                print(
                    fmt.success(
                        f"Flagged '{task.id}' — it won't be "
                        "offered again."
                    )
                )

            break

        if final_result is None:
            self.context.finish_task(passed=False)
        else:
            self.context.finish_task(
                passed=final_result.passed,
                score=final_result.score,
                max_score=final_result.max_score,
                persistence_passed=persistence_passed,
            )

        # Per-task system changes are NOT reverted here — everything is undone
        # once, at the end of the session. Only disk tasks get their practice
        # disk wiped now, because the next disk task needs a clean device.
        if getattr(task, "disk_slots", 0) > 0 and current < total:
            print()
            print(
                fmt.dim(
                    "Re-provisioning practice disks for the next task..."
                )
            )
            task_env.reset_after_task(task)
            time.sleep(1)

        if stop_requested:
            raise StopIteration

        if current < total:
            if not confirm_action(
                "Continue to next task?",
                default=True,
            ):
                raise StopIteration

    def _show_fix_suggestion(self, check, task):
        """Show specific suggestions for fixing failed checks."""
        suggestions = {
            "user_exists": "useradd -m USERNAME",
            "correct_uid": "usermod -u UID USERNAME",
            "correct_groups": "usermod -aG group1,group2 USERNAME",
            "permissions": "chmod OCTAL file",
            "service_active": "systemctl start SERVICE",
            "service_enabled": "systemctl enable SERVICE",
        }

        if check.name in suggestions:
            print(f"   How to fix: {suggestions[check.name]}")

    def _show_solution(self, task):
        """Show all hints as solution."""
        print()
        print("=" * 60)
        print("SOLUTION / HINTS")
        print("=" * 60)

        if task.hints:
            for i, hint in enumerate(task.hints, 1):
                print(f"  {i}. {hint}")

        exam_tips = getattr(task, "exam_tips", [])

        if exam_tips:
            print()
            print("EXAM TIPS:")

            for tip in exam_tips:
                print(f"  * {tip}")

        print("=" * 60)
        print()


def run_practice_mode(gui_port=None, gui_bind="0.0.0.0"):
    """Run practice mode (convenience function)."""
    session = PracticeSession(
        gui_port=gui_port,
        gui_bind=gui_bind,
    )
    session.start()
