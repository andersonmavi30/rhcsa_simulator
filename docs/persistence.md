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
