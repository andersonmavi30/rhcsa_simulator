"""Shared task-environment lifecycle for training sessions (practice + adaptive).

Exam mode already resets the box and prepares each task's preconditions
(reset practice disks + clean lab leftovers at start; inject_fault /
setup_environment per task; restore_fault / teardown_environment after). These
helpers expose that exact behavior so practice and adaptive modes get the same
real system changes and per-iteration reset — otherwise positive-config tasks
pass on default state and leftover artifacts from the previous task pollute the
next one.

Nothing new is invented here; it just calls the same functions exam.py uses.
"""

import contextlib
import logging
import re
from utils import formatters as fmt

logger = logging.getLogger(__name__)


def _parse_nmcli_connections(snapshot):
    """Parse terse nmcli connection show output into (all_names, active_names)."""
    all_names = []
    active_names = []
    for raw_line in (snapshot or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        fields = [
            part.replace(r"\:", ":")
            for part in re.split(r"(?<!\\):", line)
        ]
        if len(fields) < 5:
            continue
        name = fields[0].strip()
        device = fields[3].strip()
        active = fields[4].strip().lower() == "yes"
        if not name:
            continue
        if name not in all_names:
            all_names.append(name)
        if active and device and device != "--" and name not in active_names:
            active_names.append(name)
    return all_names, active_names


def snapshot_network_state():
    """Capture NetworkManager connections on the active execution target."""
    from validators.safe_executor import execute_safe

    result = execute_safe([
        "nmcli", "-t", "-f",
        "NAME,UUID,TYPE,DEVICE,ACTIVE,IP4.ADDRESS,IP4.GATEWAY,IP4.DNS",
        "connection", "show",
    ])
    return result.stdout if result.success else ""


def restore_network_state(snapshot=None, created_connections=None, restore_connections=None):
    """Deactivate/remove practice profiles and restore original active connections.

    Uses run_on_active_target() because nmcli down/delete/up are mutating
    operations rejected by the read-only SafeCommandExecutor allowlist.
    """
    from core.execution_target import run_on_active_target

    baseline_all, baseline_active = _parse_nmcli_connections(snapshot)
    to_restore = list(restore_connections or baseline_active)

    to_remove = []
    for name in (created_connections or []):
        if name and name not in to_restore and name not in to_remove:
            to_remove.append(name)

    for name in to_remove:
        run_on_active_target(["nmcli", "connection", "down", name])
        run_on_active_target(["nmcli", "connection", "delete", name])

    for name in to_restore:
        run_on_active_target(["nmcli", "connection", "up", name])


@contextlib.contextmanager
def preserve_network_state(task=None):
    """Snapshot NetworkManager state before a block and always restore it afterwards."""
    snapshot = snapshot_network_state()
    try:
        yield snapshot
    finally:
        created = []
        if task is not None and getattr(task, "connection_name", None):
            created.append(task.connection_name)
        restore_network_state(snapshot=snapshot, created_connections=created)


def prepare_ssh_state(task):
    from core.execution_target import run_on_active_target

    backup = f"/var/tmp/rhcsa-ssh-backup-{task.id}"

    commands = [
        ["mkdir", "-p", f"{backup}/sshd_config.d"],
        ["cp", "/etc/ssh/sshd_config", f"{backup}/sshd_config"],
        ["cp", "-a", "/etc/ssh/sshd_config.d/.", f"{backup}/sshd_config.d/"],
    ]

    for command in commands:
        result = run_on_active_target(command)
        if not result.success:
            raise RuntimeError(f"SSH backup failed: {' '.join(command)}")

    return backup


def restore_ssh_state(backup):
    from core.execution_target import run_on_active_target

    commands = [
        ["cp", f"{backup}/sshd_config", "/etc/ssh/sshd_config"],
        ["rm", "-rf", "/etc/ssh/sshd_config.d"],
        ["mkdir", "-p", "/etc/ssh/sshd_config.d"],
        ["cp", "-a", f"{backup}/sshd_config.d/.", "/etc/ssh/sshd_config.d/"],
        ["sshd", "-t"],
        ["systemctl", "reload", "sshd"],
        ["rm", "-rf", backup],
    ]

    for command in commands:
        result = run_on_active_target(command)
        if not result.success:
            raise RuntimeError(f"SSH restore failed: {' '.join(command)}")


def _report_cleanup_error(operation, error, verbose=True):
    """Log cleanup failures and show a concise warning to interactive users."""
    logger.error("%s failed: %s", operation, error)
    if verbose:
        print(fmt.warning(f"  {operation} failed; the environment may not be clean."))


def session_reset(verbose=True):
    """Start-of-session reset: fresh practice disks + remove leftover artifacts.

    Mirrors ExamSession.start(): helpers.reset_practice_loops() followed by
    lab_cleanup.clean(). Returns the cleaned artifact list, as before. Failures
    are reported instead of being silently hidden.
    """
    from utils import helpers

    # First restore any faults/preconditions still active from a previous
    # session — exams deliberately leave the environment in place for review
    # and disputes, so the NEXT session is where it gets undone.
    try:
        from tasks.troubleshooting import restore_any_active_fault
        ok, msg = restore_any_active_fault()
        if not ok and msg != "No active fault":
            _report_cleanup_error("Restoring previous task resources", msg, verbose)
    except Exception as exc:
        _report_cleanup_error("Restoring a previous troubleshooting fault", exc, verbose)

    from core import lab_machine
    remote_config = lab_machine.load_config() or {}
    remote_session = bool(remote_config.get("host") and not remote_config.get("adopted_from"))
    if not remote_session:
        try:
            helpers.reset_practice_loops()
        except Exception as exc:
            _report_cleanup_error("Resetting practice disks", exc, verbose)

    # Clear a stale exam countdown left by an interrupted exam.
    try:
        from core import exam_clock
        exam_clock.stop()
    except Exception as exc:
        logger.warning("Could not stop a stale exam clock: %s", exc)

    try:
        from core import lab_cleanup
        done = [] if remote_session else lab_cleanup.clean(dry_run=False)
    except Exception as exc:
        _report_cleanup_error("Cleaning leftover lab artifacts", exc, verbose)
        done = []

    if verbose and done:
        print(fmt.dim(f"Cleaned {len(done)} leftover lab artifact(s) from a previous session."))
    return done


def prepare_session(tasks, verbose=True):
    """Start-of-session prep shared by the training modes: reset the box to a
    clean state, then offer to install any packages the drawn tasks rely on
    (consent-gated — nothing installs silently)."""
    session_reset(verbose=verbose)
    try:
        from core import preflight
        preflight.offer_task_packages(tasks)
    except Exception as exc:
        logger.warning("Task package preflight failed: %s", exc)
        if verbose:
            print(fmt.warning("Package preflight failed; check the log if a task needs missing software."))


def setup_task(task, verbose=True):
    """Change the system for one task before the candidate works on it.

    Runs the task's own inject_fault() (break something to fix) and/or
    setup_environment() (establish a negative precondition so a positive-config
    task can't pass on default state) — the same calls exam.py makes. Returns a
    small state dict for teardown_task() to reverse.

    Console output stays GENERIC: the injection/setup message spells out
    exactly what was broken (i.e. the answer), so it goes to the log only.
    """
    state = {'fault': False, 'setup': False}
    task._environment_prepared = False
    task._resource_error = None

    try:
        from core.execution_target import target_for_task, use_execution_target

        target, vm_id = target_for_task(task)
        task.set_execution_target(target, vm_id=vm_id)

        if hasattr(task, "resolve_target_resources"):
            with use_execution_target(target):
                task.resolve_target_resources()
                if hasattr(task, "check_local_storage_binding"):
                    task.check_local_storage_binding()
                if target.is_remote and target.disk_identities:
                    from core.remote_storage import record_allocation, prepare_task
                    record_allocation(task)
                    prepare_task(task)
        if target.is_remote:
            from core.remote_network_storage import record_task
            from core.remote_storage import record_swap_file
            record_task(task)
            record_swap_file(task)
        task._resource_bound = True

        logger.info(
            "execution target assigned: %s -> %s",
            getattr(task, "id", "?"),
            vm_id,
        )
    except Exception as exc:
        logger.warning(
            "could not assign execution target for %s: %s",
            getattr(task, "id", "?"),
            exc,
        )
        task._resource_error = str(exc)
        task.description = f"Task unavailable: {exc}. Do not perform disk operations."
        task.hints = []
        if verbose:
            print(fmt.warning(task.description))
        return dict(state, unavailable=True)

    task._environment_prepared = True
    if getattr(task, 'requires_network_restore', False):
        try:
            from core.execution_target import use_execution_target

            with use_execution_target(getattr(task, "execution_target", None)):
                snapshot = snapshot_network_state()
            state['network_snapshot'] = snapshot
            task._network_snapshot = snapshot
        except Exception as exc:
            logger.warning("network snapshot error for %s: %s", getattr(task, 'id', '?'), exc)
    if getattr(task, "requires_ssh_restore", False):
        try:
            from core.execution_target import use_execution_target

            with use_execution_target(getattr(task, "execution_target", None)):
                backup = prepare_ssh_state(task)
            state["ssh_backup"] = backup
            task._ssh_backup = backup

        except Exception as exc:
            logger.warning("SSH snapshot error for %s: %s", task.id, exc)
            task._environment_prepared = False
            task._resource_error = str(exc)
            task.description = f"Task unavailable: {exc}"
            return dict(state, unavailable=True)
    if getattr(task, 'has_fault_injection', False):
        try:
            from core.execution_target import use_execution_target

            with use_execution_target(getattr(task, "execution_target", None)):
                ok, msg = task.inject_fault()
            state['fault'] = ok
            if not ok:
                task._resource_error = msg
                task.description = f'Task unavailable: {msg}'
                task.hints = []
                return dict(state, unavailable=True)
            logger.info("fault %s: %s: %s", "armed" if ok else "skipped", task.id, msg)
            if verbose:
                print(fmt.dim("  Scenario prepared — the described symptom is live.") if ok
                      else fmt.warning("  Scenario could not be set up (details in the log) — task is descriptive only."))
        except Exception as e:
            logger.warning("fault error: %s: %s", getattr(task, 'id', '?'), e)
            task._resource_error = str(e)
            task.description = f"Task unavailable: {e}"
            task.hints = []
            if verbose:
                print(fmt.warning("  Scenario setup error (details in the log)."))
            return dict(state, unavailable=True)

    if getattr(task, 'has_setup', False):
        try:
            from core.execution_target import use_execution_target

            with use_execution_target(getattr(task, "execution_target", None)):
                ok, msg = task.setup_environment()
            state['setup'] = ok
            # A False result just means no precondition was needed; stay quiet.
            logger.info("precondition %s: %s: %s", "set" if ok else "not needed", task.id, msg)
            if verbose and ok:
                print(fmt.dim("  Starting state prepared."))
        except Exception as e:
            logger.warning("setup error: %s: %s", getattr(task, 'id', '?'), e)
            task._resource_error = str(e)
            task.description = f"Task unavailable: {e}"
            task.hints = []
            if verbose:
                print(fmt.warning("  Starting-state setup error (details in the log)."))
            return dict(state, unavailable=True)

    # Sanity check: with setup done and nothing done by the candidate yet, the
    # task must NOT already be passing. If it is, the fault/precondition no-op'd
    # (or it passes on default state) and the candidate would get a free pass.
    try:
        from core import task_sanity
        from core.execution_target import use_execution_target

        with use_execution_target(getattr(task, "execution_target", None)):
            warning = task_sanity.check_task(task)
        if warning:
            logger.warning("SANITY: %s", warning)
            if verbose:
                print(fmt.warning(f"  ⚠ {warning}"))
    except Exception as e:
        logger.debug("sanity check skipped for %s: %s", getattr(task, 'id', '?'), e)

    return state


def teardown_task(task, state, verbose=True):
    """Reverse setup_task(): restore_fault() + teardown_environment()."""
    if not state:
        return
    from core.execution_target import use_execution_target

    target = getattr(task, "execution_target", None)
    if state.get('fault'):
        try:
            with use_execution_target(target):
                ok, msg = task.restore_fault()
            if verbose:
                print(fmt.dim(f"  {msg}") if ok else fmt.error(f"  Restore error: {msg}"))
        except Exception as exc:
            logger.exception("Could not restore injected fault for %s", getattr(task, 'id', '?'))
            if verbose:
                print(fmt.error("  Could not restore the task fault; check the log."))
    if state.get('setup'):
        try:
            with use_execution_target(target):
                task.teardown_environment()
        except Exception:
            logger.exception("Could not tear down task environment for %s", getattr(task, 'id', '?'))
            if verbose:
                print(fmt.error("  Could not restore the task starting state; check the log."))
    if state.get("ssh_backup"):
        try:
            with use_execution_target(target):
                restore_ssh_state(state["ssh_backup"])
            task._ssh_backup = None
        except Exception:
            logger.exception(
                "Could not restore SSH state for %s",
                getattr(task, "id", "?")
            )
    if getattr(task, 'requires_network_restore', False) or state.get('network_snapshot') is not None:
        try:
            snapshot = state.get('network_snapshot') or getattr(task, '_network_snapshot', None)
            created = [task.connection_name] if getattr(task, 'connection_name', None) else []
            with use_execution_target(target):
                restore_network_state(snapshot=snapshot, created_connections=created)
            task._network_snapshot = None
        except Exception:
            logger.exception("Could not restore network state for %s", getattr(task, 'id', '?'))
            if verbose:
                print(fmt.error("  Could not restore network state; check the log."))


def reset_after_task(task):
    """Between iterations, reset practice disks if the task consumed one.

    Non-disk tasks skip this (nothing to reset), keeping the session snappy.
    Returns True when no reset was needed or the reset completed; False when
    cleanup failed, so callers can report that the next task may inherit state.
    """
    if getattr(task, 'disk_slots', 0) <= 0:
        return True
    target = getattr(task, "execution_target", None)
    if target is not None and target.is_remote:
        if target.disk_identities and getattr(task, "_environment_prepared", False):
            from core.remote_storage import cleanup_task
            ok, msg = cleanup_task(task)
            if not ok:
                print(fmt.warning(msg))
                return False
            task._environment_prepared = False
        return True
    from core import lab_machine
    cfg = lab_machine.load_config() or {}
    if cfg.get("host") and not cfg.get("adopted_from"):
        return False
    from utils import helpers
    try:
        helpers.reset_practice_loops()
        return True
    except Exception as exc:
        logger.exception("Could not reset practice disks after task %s", getattr(task, 'id', '?'))
        print(fmt.warning("  Practice disk reset failed; the next task may inherit disk state."))
        return False


def session_teardown(tasks, verbose=True):
    """End-of-session cleanup — call this on EVERY exit path (finished, quit, or
    Ctrl-C) so returning to the menu leaves a clean box.

    It (1) reverses every task's injected fault / negative precondition, then
    (2) removes leftover lab artifacts and resets practice disks (same as the
    start-of-session reset). Safe to call even if setup never ran.
    """
    from core.execution_target import use_execution_target

    if verbose:
        print(fmt.dim("Restoring the machine to a clean state..."))
    defer_reset = False
    for task in tasks or []:
        if getattr(task, "_cleanup_deferred", False) is True:
            defer_reset = True
            print(fmt.warning("VM2 unavailable; recovery record preserved for the next session."))
            continue
        target = getattr(task, "execution_target", None)
        if target is not None and target.is_remote and target.disk_identities:
            reset_after_task(task)
            continue
        if target is not None and target.is_remote:
            if task.id == "swap_file_001":
                from core.remote_storage import cleanup_task as cleanup_swap
                result = cleanup_swap(task)
                if not result[0]:
                    print(fmt.warning(result[1]))
                continue
            from core.remote_network_storage import TASK_IDS, cleanup_task
            if task.id in TASK_IDS:
                result = cleanup_task(task)
                if result and not result[0]:
                    print(fmt.warning(result[1]))
                continue
        if getattr(task, "_resource_error", None) or (
                target is not None and target.is_remote
                and not getattr(task, "_environment_prepared", False)):
            continue
        # Unstarted remote tasks still have their constructor's local target.
        from core import lab_machine
        if lab_machine.get_host() and not getattr(task, "_environment_prepared", False):
            continue
        if getattr(task, 'has_fault_injection', False):
            try:
                with use_execution_target(target):
                    task.restore_fault()
            except Exception:
                logger.exception("Could not restore injected fault for %s", getattr(task, 'id', '?'))
        if getattr(task, 'has_setup', False):
            try:
                with use_execution_target(target):
                    task.teardown_environment()
            except Exception:
                logger.exception("Could not tear down task environment for %s", getattr(task, 'id', '?'))
        if getattr(task, "_ssh_backup", None):
            try:
                with use_execution_target(target):
                    restore_ssh_state(task._ssh_backup)
                task._ssh_backup = None
            except Exception:
                logger.exception("Could not restore SSH state for %s", getattr(task, 'id', '?'))
        if getattr(task, 'requires_network_restore', False):
            try:
                created = [task.connection_name] if getattr(task, 'connection_name', None) else []
                with use_execution_target(target):
                    restore_network_state(
                        snapshot=getattr(task, '_network_snapshot', None),
                        created_connections=created,
                    )
                task._network_snapshot = None
            except Exception:
                logger.exception("Could not restore network state for %s", getattr(task, 'id', '?'))
    # Remove candidate-created artifacts (files, mounts, swap, units, …) and
    # reset practice disks so the box is back to a clean, vanilla state.
    if not defer_reset:
        session_reset(verbose=False)
