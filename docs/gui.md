# GUI (Web Task Panel) Guide

The RHCSA Simulator includes a built-in HTTP task panel (`core/task_gui.py`) using only the Python standard library. It is **enabled by default** in every mode and can be disabled with `--no-gui`.

## Starting the Panel

```bash
python3 rhcsa_simulator.py --practice services --gui
python3 rhcsa_simulator.py --exam
python3 rhcsa_simulator.py --exam --no-gui
```

By default, the panel binds `0.0.0.0` and prints local and LAN URLs at session start. To restrict access to VM1 only, use a loopback bind address (or SSH port forwarding):

```bash
ssh -L <PORT>:127.0.0.1:<PORT> root@<VM1_IP>
```

## How CLI and GUI Share the Same Controller

- The panel receives the **exact same `task` objects** created by the active session.
- `build_state()` exposes each task's real `host` (from `task.execution_target.host` when remote) and `vm_id` (`vm1`, `vm2`, or `vm3`).
- Submitting from the panel sets an event in `core/panel_control.py` (`PanelController.request_validate()`); validation always executes on the main session thread through `core.validator.ValidationEngine`.
- The panel never runs shell commands directly and never modifies `firewalld`.

## Closing & Cleanup

- Closing the browser tab does **not** kill the session or block cleanup.
- Exiting the CLI session (completion, quit, or `Ctrl+C`) always closes the panel and runs `task_env.session_teardown()`.
