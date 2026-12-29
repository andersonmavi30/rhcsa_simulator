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
- **Storage:** For remote storage tasks, attach disposable virtual disks (at least 500 MiB each; 1–2 GB recommended). VM2 disks must be explicitly authorized. Controller-local loop devices remain supported for standalone mode.

## Authorize the VM2 disk pool from VM1

After explicitly registering VM2 in Setup → 7, open **Setup → 8 (Authorize
disposable practice disks on VM2)**. Select only virtual disks dedicated to
the simulator and type `AUTHORIZE`. This stores stable `/dev/disk/by-id/`
identifiers in `/var/lib/rhcsa-simulator/practice_devices.conf` on VM2. It does
not format or wipe anything. A disk must be blank, writable, without child
partitions, mounts or detected signatures; an unmounted disk is not necessarily
empty. If no stable identifier is available, assign a unique disk serial in
the hypervisor instead of guessing a device name.

The displayed task uses the actual device resolved on VM2, not a VM1 loop name.
The exam reserves distinct disks; an Extend VG scenario needs two. If an
identity changes, no eligible disk exists, or the cleanup cannot verify
ownership, the simulator stops rather than selecting a different disk.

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
