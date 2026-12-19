# Three-VM Laboratory Topology

| VM | Role | Function |
|---|---|---|
| VM1 | simulator | Runs the simulator and controls the session |
| VM2 | practice | Registered RHEL practice and reboot target |
| VM3 | rescue/NFS/remote | Rescue, NFS or remote-service scenarios |

Safety rules:

- VM2 must be explicitly registered.
- VM1 is never a reboot target.
- VM3 is auxiliary.
- All hosts must be distinct.
- SSH key authentication must work before reboot.
