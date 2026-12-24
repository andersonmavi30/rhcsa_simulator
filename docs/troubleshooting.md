# Troubleshooting Guide

## Repository & Tests

- **Symptom:** `pytest` fails with `PermissionError: '/var/lib/rhcsa-simulator'` in `test_exam_mode.py::TestExamGeneration::test_generates_correct_count`.
  - **Cause:** Running the e2e exam test as a non-root user.
  - **Fix:** Run e2e tests as root on your lab VM, or run unit tests with `pytest tests/unit/ -q`.

## SSH

- **Symptom:** `Permission denied` or `BatchMode` prompt failure.
  - **Diagnostic:** `ssh -o BatchMode=yes root@<VM_IP> true`
  - **Fix:** Verify `~/.ssh` (`700`), `authorized_keys` (`600`), and re-run `ssh-copy-id`. See [ssh-registration.md](ssh-registration.md).

## Task Routing

- **Symptom:** Task runs locally on VM1 instead of VM2/VM3.
  - **Diagnostic:** Check `/var/lib/rhcsa-simulator/lab_machine.conf` and `nfs_server.conf`.
  - **Fix:** Re-link VM2/VM3 via Setup menu and verify `target_for_task()` resolves `vm2`/`vm3`.

## NFS

- **Symptom:** `showmount -e <VM3_IP>` fails or times out.
  - **Diagnostic:** `systemctl status nfs-server` and `firewall-cmd --list-services` on VM3.
  - **Fix:** Enable `nfs-server`, run `exportfs -rav`, and open `nfs`, `mountd`, `rpc-bind`. See [nfs-setup.md](nfs-setup.md).

## Reboot & Persistence

- **Symptom:** `vm_unavailable` after reboot.
  - **Cause:** VM2 did not come back on SSH before timeout, or connectivity dropped during post-reboot validation.
  - **Diagnostic:** Check VM2 console, `systemctl is-system-running`, `hostnamectl`, and `/etc/machine-id`.
  - **Fix:** Restore connectivity; the recovery checkpoint is preserved when cleanup fails. See [persistence.md](persistence.md).

## Generated Artifacts

| Path | Type | Versioned? | Notes |
| --- | --- | --- | --- |
| `data/rhcsa_simulator.db` | SQLite progress/history DB | No | Ignored in `.gitignore` |
| `data/session_recovery/` | Atomic JSON checkpoints | No | Ignored in `.gitignore`; cleared after clean teardown |
| `data/logs/` | Runtime logs | No | Ignored in `.gitignore` |
| `data/results/` | Exported exam results | No | Ignored in `.gitignore` |
| `data/disputes/` | Local dispute reports | No | Ignored in `.gitignore` |
| `/var/lib/rhcsa-simulator/` | VM configs, active faults, loop images | No (outside repo) | Managed by simulator Setup/Reset |
