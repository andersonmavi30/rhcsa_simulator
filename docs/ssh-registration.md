# SSH Registration Guide

The simulator executes remote tasks on **VM2** and **VM3** through `core/lab_machine.py` using unattended key-based SSH (`BatchMode=yes`). No agent is installed on remote VMs.

## 1. Generate an SSH Key on VM1

```bash
ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_ed25519
```

- `-t ed25519`: modern Ed25519 key type.
- `-N ''`: empty passphrase for unattended automation.
- `-f ~/.ssh/id_ed25519`: private key path (`~/.ssh/id_ed25519.pub` is the public key).

## 2. Copy the Public Key to VM2 and VM3

```bash
ssh-copy-id root@<VM2_IP>
ssh-copy-id root@<VM3_IP>
```

## 3. Verify Unattended Authentication

```bash
ssh -o BatchMode=yes root@<VM2_IP> true
ssh -o BatchMode=yes root@<VM3_IP> true
```

Both commands should exit with status `0` without prompting for a password.

## 4. Verify Host Key Fingerprints

```bash
ssh-keygen -F <VM2_IP>
ssh-keygen -F <VM3_IP>
```

## Troubleshooting

| Symptom | Common Cause | Diagnostic / Fix |
| --- | --- | --- |
| `Permission denied` | Key missing or wrong permissions | Check `~/.ssh` (`700`) and `~/.ssh/authorized_keys` (`600`), re-run `ssh-copy-id`. |
| `Connection refused` | `sshd` stopped or wrong port | Run `systemctl status sshd` on the target VM. |
| `No route to host` | NAT vs private network mismatch | Confirm both VMs share a private host-only network and verify `ip -br addr`. |
| `Host key verification failed` | VM rebuilt or IP reused | Remove stale entry with `ssh-keygen -R <IP>` and reconnect. |
| Firewall blocking SSH | `ssh` service not allowed | `firewall-cmd --permanent --add-service=ssh && firewall-cmd --reload`. |
