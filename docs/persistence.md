# Persistence and Recovery

The simulator validates persistent tasks in two stages:

1. Runtime validation before reboot.
2. Independent validation after reboot.

Recovery checkpoints store:

- session ID;
- task ID;
- generated parameters;
- active task;
- partial results;
- baseline and expected state;
- remaining time;
- target VM;
- setup and fault state.

Checkpoints are written atomically to:

`data/session_recovery/<session_id>.json`

Cleanup is blocked until post-reboot validation completes.

Persistence classes:

- `runtime_only`
- `persistent_without_reboot`
- `persistent_with_reboot`
- `remote`

## Remote Execution Guarantees

- `SessionContext.capture_task_baseline()` executes read-only probe commands via `execute_safe()` inside `use_execution_target()`, storing `vm_target`, `original`, `expected`, and `validation_commands` without reading VM1's local state.
- `SessionContext.load_recovery_checkpoint()` restores `baselines` alongside `generated_tasks`, `partial_results`, `time_remaining_seconds`, and `vm_target`.
- `RebootEngine.simulate_reboot(..., target=target)` runs boot-critical checks on the assigned target.
- `PostRebootValidator` classifies SSH/timeout/connectivity errors as `vm_unavailable` rather than `configuration_lost`.
- `RecoveryCleanup` preserves the recovery checkpoint when teardown fails so recovery can be retried after connectivity returns.
