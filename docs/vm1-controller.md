# VM1 — Controller Guide

**VM1** is the simulator controller node. It runs the RHCSA Simulator CLI and GUI, stores session state and checkpoints, runs the validation engine, and dispatches task operations to **VM2** and **VM3** over SSH.

## Role & Responsibilities

- Runs the simulator CLI and optional web task panel (GUI).
- Stores SQLite history (`data/rhcsa_simulator.db`), logs (`data/logs/`), and recovery checkpoints (`data/session_recovery/`).
- Orchestrates task setup, fault injection, validation, post-reboot validation, and cleanup via `core.execution_target.ExecutionTarget`.
- Connects unattended to **VM2** and **VM3** using key-based SSH (`BatchMode=yes`).
- Must **not** receive normal practice tasks when remote lab hosts are configured.

## Recommended Configuration

- **OS:** RHEL 10.x (or Rocky Linux 9/10 for development)
- **User:** `root`
- **Network:** NAT (for updates/git) + private host-only network (e.g. `10.10.30.16/24`)
- **Python:** 3.6+ (system Python or virtualenv at `/opt/venvs/rhcsa_simulator`)
- **State directories:** `/var/lib/rhcsa-simulator/` (VM links & active fault state) and repository `data/`

## Setup & Verification

```bash
hostnamectl
ip -br addr
python --version
git status -sb
```

Verify connectivity to VM2 and VM3:

```bash
ssh -o BatchMode=yes root@<VM2_IP> true
ssh -o BatchMode=yes root@<VM3_IP> true
```

## Safety Rules

- Never use VM1 as a reboot target (`core.vm_reboot.VMRebootController` explicitly rejects local hosts and local IP addresses).
- Keep `ExecutionTarget` routing active so tasks operate on VM2 (`practice_vm`) or VM3 (`rescue_vm`).
- Run the simulator from your configured virtualenv when using one.
