# RHCSA Task Bank Audit — 2G.9

**Author:** Anderson Martínez Virviescas  
**Repository:** RHCSA Simulator  
**Audit date:** 2026-12-11

## Inventory

| Metric | Value |
|---|---:|
| Total registered tasks | 204 |
| Official tasks | 202 |
| Challenge tasks | 2 |
| v9 tasks | 191 |
| v10 tasks | 195 |
| Shared v9/v10 tasks | 182 |
| v9-only tasks | 9 |
| v10-only tasks | 13 |
| Objective groups represented | 24 |
| Detected variants | 0 |

## Tasks by category

| Category | Count |
|---|---:|
| `boot` | 10 |
| `boot_recovery` | 6 |
| `containers` | 8 |
| `essential_tools` | 12 |
| `filesystems` | 6 |
| `firewall` | 10 |
| `flatpak` | 5 |
| `journalctl` | 4 |
| `lvm` | 10 |
| `network_storage` | 4 |
| `networking` | 15 |
| `packages` | 8 |
| `partitioning` | 5 |
| `permissions` | 8 |
| `processes` | 9 |
| `repos` | 6 |
| `scheduling` | 7 |
| `scripting` | 6 |
| `selinux` | 9 |
| `services` | 10 |
| `ssh` | 7 |
| `swap` | 3 |
| `systemd_timers` | 8 |
| `time_services` | 6 |
| `troubleshooting` | 7 |
| `users_groups` | 13 |

## Tasks by domain

| Domain | Count |
|---|---:|
| D1 | 19 |
| D2 | 20 |
| D3 | 34 |
| D4 | 30 |
| D5 | 22 |
| D6 | 33 |
| D7 | 23 |
| D8 | 13 |
| D9 | 8 |

## Tasks by objective group

| Objective | Count |
|---|---:|
| `bash_scripting` | 6 |
| `boot_recovery` | 6 |
| `cron_and_at` | 7 |
| `firewall_configuration` | 10 |
| `logging_and_journals` | 4 |
| `lvm` | 10 |
| `manage_containers` | 8 |
| `network_configuration` | 15 |
| `nfs_and_autofs` | 4 |
| `normal_reboot_shutdown` | 10 |
| `package_management` | 13 |
| `partitions_and_filesystems` | 11 |
| `process_management` | 9 |
| `remote_ssh_access` | 7 |
| `repository_management` | 6 |
| `selinux_modes_contexts` | 9 |
| `shell_access` | 12 |
| `swap` | 3 |
| `systemd_services` | 10 |
| `systemd_timers` | 8 |
| `time_services` | 6 |
| `troubleshooting` | 7 |
| `ugo_rwx_permissions` | 8 |
| `users_and_groups` | 13 |

## Coverage

All registered official objective groups currently have at least one task:

- Objective groups represented: **24**
- Objective groups without tasks: **0**
- Objective-group coverage: **100%**

The official syllabus contains 58 textual objective statements. Those statements are grouped by the simulator into objective identifiers such as `package_management`, `lvm`, `network_configuration`, and `bash_scripting`. Therefore, the 100% figure refers to simulator objective-group coverage, not a claim that every textual statement has an independent task.

## Version matrix

- v9: 191 tasks
- v10: 195 tasks
- Shared: 182 tasks
- v9-only: 9 tasks
- v10-only: 13 tasks

## Challenge isolation

Challenge tasks: challenge_permissions_shared_001, challenge_services_recovery_001

Official modes exclude all `challenge_only=True` tasks. Challenge mode selects only explicitly marked Challenge tasks.

## Remaining work

No uncovered simulator objective groups remain. Future work is limited to expanding variants, adding deeper per-statement traceability, and validating package/service-dependent scenarios on fully provisioned RHEL environments.

## Runtime audit (2026-12-29)

See [task-bank runtime audit](task-bank-runtime-audit.md) and the [per-task matrix](task-bank-audit.csv).
