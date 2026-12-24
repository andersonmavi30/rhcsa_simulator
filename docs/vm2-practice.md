# VM2 — Practice Machine Guide

**VM2** is the primary RHEL practice node. All normal tasks (Practice, Adaptive, Exam, Challenge, and Learn practice topics) run setup, fault injection, validation, post-reboot validation, and cleanup on VM2.

## Role & Responsibilities

- Target for normal RHCSA tasks (`execution_role = "practice_vm"`, `vm_id = "vm2"`).
- Primary reboot target for persistence validation.
- NFS client for `network_storage` tasks served by **VM3**.
- Should be a dedicated, snapshottable throwaway VM.

## Recommended Configuration

- **OS:** RHEL 10.x (minimal install plus required task packages as needed)
- **User:** `root`
- **Network:** Private host-only network (e.g. `10.10.30.17/24`) + optional NAT
- **Services:** `sshd`, `NetworkManager`, `systemd` enabled and running
- **SELinux:** `Enforcing`
- **SSH access:** Public key from VM1 installed in `/root/.ssh/authorized_keys`
- **Storage:** Optional spare disk (e.g. 1–2 GB) or simulator-managed loop devices

## Verification from VM1

```bash
ssh -o BatchMode=yes root@<VM2_IP> hostnamectl
ssh -o BatchMode=yes root@<VM2_IP> systemctl is-system-running
ssh -o BatchMode=yes root@<VM2_IP> ip -br addr
```

Confirm:

- Passwordless `BatchMode=yes` SSH succeeds.
- Hostname and `/etc/machine-id` remain stable across reboots.
- SSH automatically returns after `systemctl reboot`.

## Warning

Tasks modify real system state (users, services, firewall rules, SELinux contexts, LVM/partitions, cron/timers, networking). Always take a snapshot before a session and never run this on a production machine.
