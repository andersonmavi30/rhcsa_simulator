# VM3 — Rescue / NFS Server Guide

**VM3** is the auxiliary laboratory node dedicated to NFS exports and rescue/remote-service scenarios (`execution_role = "rescue_vm"`, `vm_id = "vm3"` for explicitly auxiliary tasks). NFS client tasks require the server but execute on VM2..

## Role & Responsibilities

- Hosts NFS exports mounted by **VM2** during `network_storage` tasks.
- Serves optional auxiliary/rescue scenarios.
- Is **not** the target of normal practice tasks.
- Must **not** be rebooted unless a task explicitly requires it.

## NFS Server Setup

```bash
dnf install -y nfs-utils
systemctl enable --now nfs-server
systemctl status nfs-server
```

Expected export paths:

- `/exports/rhcsa/data`
- `/exports/rhcsa/shared`
- `/exports/rhcsa/public`
- `/exports/rhcsa/guests`

Configure firewalld:

```bash
firewall-cmd --permanent --add-service=nfs
firewall-cmd --permanent --add-service=mountd
firewall-cmd --permanent --add-service=rpc-bind
firewall-cmd --reload
```

## Verification from VM1 or VM2

```bash
showmount -e <VM3_IP>
```

## Safety Rules

- Do not remove or overwrite exports unrelated to the simulator.
- Do not point simulator exports at production paths.
- Unmount shares on **VM2** before removing or re-exporting directories on **VM3**.
- Confirm private-network connectivity from both **VM1** and **VM2**.
