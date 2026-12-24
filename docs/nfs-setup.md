# NFS Configuration Guide

This guide describes configuring **VM3** as the NFS server for `network_storage` tasks practiced on **VM2**.

## 1. Install and Start `nfs-server` on VM3

```bash
dnf install -y nfs-utils
systemctl enable --now nfs-server
```

## 2. Create Export Directories

```bash
mkdir -p /exports/rhcsa/{data,shared,public,guests}
```

Add entries to `/etc/exports` restricting access to your lab subnet (or VM2's IP), for example:

```text
/exports/rhcsa/data    10.10.30.0/24(rw,sync,no_root_squash)
/exports/rhcsa/shared  10.10.30.0/24(rw,sync,no_root_squash)
/exports/rhcsa/public  10.10.30.0/24(ro,sync)
/exports/rhcsa/guests  10.10.30.0/24(rw,sync,no_root_squash)
```

Apply exports:

```bash
exportfs -rav
```

## 3. Configure SELinux and Firewalld on VM3

If SELinux is enforcing, verify context compatibility for `/exports/rhcsa` and open the NFS services:

```bash
firewall-cmd --permanent --add-service=nfs
firewall-cmd --permanent --add-service=mountd
firewall-cmd --permanent --add-service=rpc-bind
firewall-cmd --reload
```

## 4. Verify from VM3, VM1, and VM2

```bash
exportfs -v
systemctl is-active nfs-server
showmount -e <VM3_IP>
```

## 5. Register VM3 in the Simulator

Use the simulator **Setup** menu on VM1 to link the NFS server (`core/nfs_server.py`). Once configured:

- Tasks with `requires_nfs_server = True` target **VM3** (`vm3`) for server checks.
- **VM2** acts as the NFS/autofs client.
- Local NFS mode is used only when `nfs_server` config explicitly sets `"local": true`.

## 6. Cleanup

Always unmount NFS/autofs mounts on **VM2** before removing or changing exports on **VM3** to prevent stale file handles.
