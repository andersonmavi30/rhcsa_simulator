# Three-VM Laboratory Topology

| VM | Role | Function |
|---|---|---|
| VM1 | simulator | Runs the simulator and controls the session |
| VM2 | practice | Registered RHEL practice and reboot target |
| VM3 | rescue/NFS/remote | Rescue, NFS or remote-service scenarios |

Safety rules:

- VM2 must be explicitly registered.
- VM1 is never a reboot target.
- VM3 is auxiliary.
- All hosts must be distinct.
- SSH key authentication must work before reboot.
- All task lifecycle hooks (`setup_environment`, `inject_fault`, `validate`, `validate_persistence`, `restore_fault`, `teardown_environment`) execute through the task's assigned `ExecutionTarget` (`core/execution_target.py`).
- CLI and GUI share the same session controller (`core/panel_control.py` triggers grading on the main thread via `core/validator.py`).
- See [task-routing-matrix.md](task-routing-matrix.md) for the full routing matrix and live 3-VM verification checklist.
