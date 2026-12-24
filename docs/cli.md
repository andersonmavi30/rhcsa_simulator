# CLI Guide

The simulator entry point is `rhcsa_simulator.py` (also installed as `rhcsa-simulator` by `./install.sh`).

## Main Flags

```bash
python3 rhcsa_simulator.py --help
python3 rhcsa_simulator.py --learn [CATEGORY]
python3 rhcsa_simulator.py --practice CATEGORY
python3 rhcsa_simulator.py --adaptive
python3 rhcsa_simulator.py --exam [--progressive]
python3 rhcsa_simulator.py --challenge
python3 rhcsa_simulator.py --quick [CATEGORY]
```

Additional utility flags:

```bash
python3 rhcsa_simulator.py --list-categories
python3 rhcsa_simulator.py --no-gui
python3 rhcsa_simulator.py --exam-version 9|10
python3 rhcsa_simulator.py --export-code
python3 rhcsa_simulator.py --import-code CODE [--import-mode replace|merge]
```

## Shared Behavior

- All modes route task setup, fault injection, validation, post-reboot validation, and cleanup through `core.execution_target.ExecutionTarget`.
- When **VM2** / **VM3** are linked, tasks target the remote VMs automatically; otherwise they fall back to local execution (`vm1`).
- State files are written under `data/` (`rhcsa_simulator.db`, `logs/`, `session_recovery/`).

## Common Errors

| Error | Cause / Action |
| --- | --- |
| VM2 not linked | Register VM2 via Setup menu or `core.lab_machine`. |
| VM3 not configured | Configure NFS server via Setup menu or `core.nfs_server`. |
| SSH auth failed | Follow [ssh-registration.md](ssh-registration.md). |
| Missing package | Use preflight install prompt or `dnf install -y <pkg>`. |
| Insufficient disks | Simulator creates loop devices under `/var/lib/rhcsa-simulator`. |
| Interrupted session | Check `data/session_recovery/` and run Setup → Reset Machine if needed. |
