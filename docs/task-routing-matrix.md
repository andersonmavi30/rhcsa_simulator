# Task Routing Matrix (`ExecutionTarget`)

Every task executes its full lifecycle against a single assigned
`core.execution_target.ExecutionTarget`:

| Role (`execution_role`) | Default VM | Purpose |
| --- | --- | --- |
| `controller` | `vm1` | Simulator controller only (never modified by practice tasks) |
| `practice_vm` | `vm2` | All normal RHCSA tasks (setup, fault injection, validation, post-reboot validation, restore, teardown) |
| `rescue_vm` | `vm3` | NFS server provisioning and explicitly auxiliary/rescue tasks |

## Resolution Order (`target_for_task`)

1. If `task.execution_role == "controller"` -> local target (`vm1`).
2. If `task.execution_role == "rescue_vm"` (or a legacy task has no explicit role and requires an NFS server) -> configured NFS host (`vm3`), or local (`vm1`) only when `nfs_server` config explicitly sets `"local": true`.
3. NFS/autofs client tasks explicitly use `practice_vm`; `requires_nfs_server` gates availability, not client execution. If `lab_machine` config defines a `host` -> SSH target (`vm2`).
4. Fallback when no remote VM is configured -> local target (`vm1`).

## Lifecycle Guarantees

- `core/task_env.py` assigns the target in `setup_task()` and wraps `inject_fault()`, `setup_environment()`, sanity check, `restore_fault()`, and `teardown_environment()` in `use_execution_target()`.
- `core/exam.py` calls `_assign_execution_targets()` before `_inject_exam_faults()` and `_setup_task_environments()`, wrapping each call in `use_execution_target()`.
- `core/validator.py` wraps `validate()` and `validate_persistence()` in `use_execution_target()`.
- `core/post_reboot_validator.py` wraps `validate_persistence()` in `use_execution_target()`.
- `core/recovery_cleanup.py` wraps `teardown_environment()` in `use_execution_target()`.
- `validators/safe_executor.py` validates every command with `SafeCommandExecutor._validate_command_security()` and routes approved commands to the active remote target instead of local `subprocess.run()`.
- CLI and GUI (`core/panel_control.py`) share the same session validation path: the GUI sets `submit_requested` and the main thread grades through `ValidationEngine`.

## Five-Mode Routing Summary

| Mode | Target Assignment | Baseline & Validation | Cleanup |
| --- | --- | --- | --- |
| `learn` | `PracticeSession._run_practice_task()` -> `task_env.setup_task()` | Same `ExecutionTarget` | `task_env.session_teardown()` |
| `practice` | `task_env.setup_task()` before `_start_context_task()` | `vm_id` recorded in `start_task`, `baselines`, and `persistence_contract` | `task_env.session_teardown()` |
| `adaptive` | `task_env.setup_task()` per task | Fresh target per task (no leak) | `task_env.session_teardown()` |
| `exam` | `ExamSession._assign_execution_targets()` before setup/faults | Bound via `use_execution_target()` | Keeps exam state for review; recorded cleanup on next session |
| `challenge` | Inherits `PracticeSession._run_practice_task()` | Isolated from official Exam/Study Tracker | `task_env.session_teardown()` |

## Category → Tasks → Target Matrix (Generated from `TaskRegistry`)

26 categories, 204 registered tasks (`vm2` for practice including NFS clients, `vm3` for NFS server/rescue, `vm1` fallback only when unconfigured):

| Category | Tasks | Default Target(s) | Persistent | Requires Reboot | Disk Tasks |
| --- | ---: | --- | ---: | ---: | ---: |
| `boot` | 10 | `vm2` | 6 | 4 | 0 |
| `boot_recovery` | 6 | `vm2` | 2 | 5 | 0 |
| `containers` | 8 | `vm2` | 4 | 0 | 0 |
| `essential_tools` | 12 | `vm2` | 0 | 0 | 0 |
| `filesystems` | 6 | `vm2` | 1 | 0 | 6 |
| `firewall` | 10 | `vm2` | 8 | 0 | 0 |
| `flatpak` | 5 | `vm2` | 1 | 0 | 0 |
| `journalctl` | 4 | `vm2` | 1 | 0 | 0 |
| `lvm` | 10 | `vm2` | 9 | 0 | 10 |
| `network_storage` | 4 | `vm2` | 3 | 0 | 0 |
| `networking` | 15 | `vm2` | 10 | 0 | 0 |
| `packages` | 8 | `vm2` | 0 | 0 | 0 |
| `partitioning` | 5 | `vm2` | 1 | 0 | 5 |
| `permissions` | 9 | `vm2` | 1 | 0 | 0 |
| `processes` | 9 | `vm2` | 0 | 0 | 0 |
| `repos` | 6 | `vm2` | 5 | 0 | 0 |
| `scheduling` | 7 | `vm2` | 5 | 0 | 0 |
| `scripting` | 6 | `vm2` | 0 | 0 | 0 |
| `selinux` | 9 | `vm2` | 6 | 0 | 0 |
| `services` | 11 | `vm2` | 6 | 0 | 0 |
| `ssh` | 7 | `vm2` | 0 | 0 | 0 |
| `swap` | 3 | `vm2` | 3 | 0 | 1 |
| `systemd_timers` | 8 | `vm2` | 6 | 0 | 0 |
| `time_services` | 6 | `vm2` | 1 | 0 | 0 |
| `troubleshooting` | 7 | `vm2` | 0 | 0 | 0 |
| `users_groups` | 13 | `vm2` | 9 | 0 | 0 |

## Verification

Run the routing, persistence, reboot, mode, and category suites:

```bash
pytest tests/unit/test_execution_target.py tests/unit/test_safe_executor.py tests/unit/test_phase_a_persistence.py tests/unit/test_phase_a_modes.py tests/unit/test_phase_a_categories.py tests/unit/test_step4_modes_audit.py tests/unit/test_step5_category_audit.py
```

## Live 3-VM Validation Checklist (Run on VM1 -> VM2/VM3)

- [ ] Practice, Adaptive, Exam, Challenge, and Learn launch and grade via CLI and GUI
- [ ] Normal tasks (service, user, network, firewall, SELinux, LVM, timer) modify and validate only VM2
- [ ] NFS tasks use VM3 as server and VM2 as client
- [ ] VM1 state remains unchanged after full sessions
- [ ] Persistent task reboot cycle validates baseline, change, reboot, SSH readiness, post-reboot validation, hostname/fingerprint, and cleanup
