# Phase B: storage, network storage and persistence

## Scope and evidence / Alcance y evidencia

VM1 is the controller. VM2 runs candidate storage and NFS-client operations.
VM3 serves NFS. The automated regression suite uses isolated mocks and a
stateful fake SSH executable. It never formats or mounts a real disk.

VM1 es el controlador, VM2 ejecuta las operaciones del candidato y VM3
sirve NFS. Las pruebas automatizadas utilizan mocks y un emulador SSH con estado.
No equivalen a un arranque real de Rocky/RHEL, un filesystem real o una
conexión NFS real. No marcar la aceptación física como completada hasta
ejecutarla sobre las tres VMs.

### Automated evidence / Evidencia automatizada

| Area | Evidence | Live acceptance |
| --- | --- | --- |
| Allocation | Stable authorized identifiers; blank-state check; distinct assigned disks; alternate NVMe/virtio names; reject missing/changed identities and mounted/signed/system disks | Setup → 8, compare device identities on VM2 |
| LVM | End-to-end emulated PV → VG → LV → format → mount → UUID; wrong VG, size, mount and fstab fail; verified boot ID change; cleanup preserves root mount | Run full workflow on real VM2, ext4/XFS, extend VG and LV |
| Filesystems | Remote allocation across registered disk tasks, filesystem extension probes, UUID and exact device validation | Create/format XFS and ext4; mount, extend and unmount |
| Partition/swap | Remote allocation, exact partition/source validation, persistent swap and owned swap-file record | Create a GPT partition, swap partition, swap file; test after reboot |
| NFS | Stateful SSH emulation of persistent NFS client on VM2, VM3 untouched; wrong server rejected | Temporary and persistent mounts from VM3 after reboot |
| Autofs | Direct/indirect/wildcard configuration validated against actual target; indirect child triggered in emulator | Trigger `/shares/docs`, direct `/data`, wildcard `/home/guests/user1`; observe idle expiry |
| Recovery | Runtime grading, checkpoint, verified changed boot ID, stable machine identity, post-reboot grading and recorded cleanup | Actual authorized VM2 reboot; VM1 remains running; verify persistence |
| Cleanup | Refuse changed disk identities/shared VG; exact fstab cleanup preserves root and unrelated entries | Check no lab mounts, active swap or stale files after session |

Run the tests from an isolated clone as a nonprivileged user:

```bash
python -m pytest -q tests/unit/test_phase_b_storage.py tests/e2e/test_phase_b_lab_emulation.py
python -m pytest -q
git diff --check
```

## Live Phase B acceptance checklist / Validación pendiente en las VMs reales

Before a live test: create snapshots of **all three dedicated lab VMs**. Use
real Rocky/RHEL 9/10 with LVM, util-linux, parted, e2fsprogs, xfsprogs,
nfs-utils, autofs, Python and SSH installed as needed. Never test on production.

1. On VM1, confirm explicit SSH registration for VM2 (Setup → 7) and NFS
   provisioning for VM3 (Setup → 6). Verify VM2 and VM3 are different hosts.
2. On VM2, inspect `lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS` and
   `ls -l /dev/disk/by-id`. On VM1 select Setup → 8 and authorize only
   new, disposable virtual disks. If previous lab state remains, safely
   inspect or revert the VM2 snapshot first; do not clear unknown disks.
3. On VM1 launch `python rhcsa_simulator.py --practice lvm --no-gui`. Test
   full LVM with the displayed disk and an exact fstab UUID. Confirm wrong
   size/source fails. Verify extension separately, including two-disk VG
   extension when the pool has at least two disks.
4. Repeat for `filesystems`, `partitioning` and `swap`. Use only the
   current task's assigned disk. In each persistent Practice task, when
   offered, explicitly authorize **VM2** reboot; the simulator checks
   boot-critical configuration, snapshots its runtime result and waits for
   a new boot ID and matching machine identity before post-reboot grading.
5. Practice `network_storage` on VM2. VM3 exports must stay available.
   Test temporary and persistent NFS, indirect, direct and wildcard autofs.
   After accessing the test path use `findmnt -t nfs,nfs4` to verify the actual
   child and source, then leave the directory and wait for its configured idle
   timeout. Query `findmnt -t nfs,nfs4` without accessing the automount path;
   the child NFS mount should expire (the autofs parent itself can remain).
6. Check completion and cleanup: VM2 must have no task-owned mounts or active
   swap remaining after training; authorized disks should be reusable. A failed
   cleanup is deliberately retained in the recovery record. Inspect and resolve
   it before reusing the disk; do not erase the recovery record or run a broad
   wipe to bypass the protection.
7. Verify VM1 was not used as the storage/NFS client or reboot target, VM3
   stayed the NFS server, and the session preserves pre/post-reboot evidence.
   Check all Phase B results before moving to Phase C.

## Phase C preliminary audit / Auditoría preliminar

- Repeat the full suite and CLI help/category discovery from a fresh clone.
- The no-direct-subprocess-in-tasks regression passes. This alone does **not**
  establish that every Python file read/write is target-aware. In particular,
  audit direct path use in `tasks/troubleshooting.py`, file validators and
  other non-storage categories; ensure remote restores never touch controller
  files. Test interrupted and unreachable VM cleanup.
- Exercise Learn, Practice, Adaptive, Exam and Challenge from CLI and GUI on
  a fresh Rocky/RHEL lab. Exam intentionally retains its environment for review.
- Real reboot and automount timeout, all physical storage behaviors and full
  setup/reset on a fresh machine require the live lab. Do not merge develop
  into main before the final acceptance and user review.

## SSH/SCP acceptance (additional live checks)

All seven SSH exercises grade on their assigned ExecutionTarget. SCP checks
the exact source content (push/pull) and recursive tree with at least two
files, rather than accepting arbitrary nonempty destinations. Key generation
uses a dedicated practice key path and never moves a registered login key.
Authorized keys must contain the requested source public key, with the
expected ownership and permissions. Client configuration is checked in the
requested Host block. These exercises do not prove which command a candidate
used; they grade the resulting state.

When VM1 uses a registered root SSH connection to VM2, the SSHD exercise
requests key-only root access (`PermitRootLogin prohibit-password` and
`PubkeyAuthentication yes`) plus disabled password authentication instead of
locking the controller out with `PermitRootLogin no`. Validate with
`sshd -t` before reloading SSHD. Never disable the controller's registered
access. Existing login keys and authorized_keys entries are not automatically
deleted, and the candidate should use disposable practice resources.

Live acceptance: run `--practice ssh --no-gui` in VM1, carry out each
exercise in VM2 (localhost in the SCP prompts refers to VM2), and verify its
score. Confirm wrong content is rejected and VM1 remains connected before
closing the SSH portion of Phase B.

### NetworkManager connection creation (`net_create_conn_001`)

Before presenting this exercise, the simulator must successfully list
`NAME,UUID,TYPE,DEVICE,ACTIVE` on the selected practice target. An existing
profile with the proposed practice name makes the exercise unavailable,
including an inactive profile. Cleanup refuses to run without a valid
snapshot. It identifies a new dummy profile by UUID, never by name alone,
checks each mutation, and reactivates only previously active profiles that
are no longer active, by UUID and original device. Cleanup failures are
reported rather than counted as successful. This is a profile lifecycle
snapshot, not a backup of all NetworkManager settings.

On the physical RHEL lab, check that the original management connection
remains active and that the task's newly created dummy profile disappears
after practice teardown. Do not take the management connection down to test
recovery. The automated regression models the remote NetworkManager command
contract; it does not execute NetworkManager or prove live connectivity.
