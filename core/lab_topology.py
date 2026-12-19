"""
Three-VM RHCSA persistence topology.

VM1: simulator and control
VM2: primary RHEL practice VM
VM3: rescue, NFS or remote-services VM
"""

from dataclasses import dataclass


class LabTopologyError(RuntimeError):
    """Raised when the three-VM topology is incomplete or unsafe."""


@dataclass(frozen=True)
class LabVM:
    name: str
    role: str
    host: str
    user: str = "root"


@dataclass(frozen=True)
class LabTopology:
    control: LabVM
    practice: LabVM
    auxiliary: LabVM

    def validate(self):
        vms = (self.control, self.practice, self.auxiliary)
        hosts = [vm.host for vm in vms]

        if len(set(hosts)) != 3:
            raise LabTopologyError(
                "The three laboratory VMs must have distinct hosts"
            )

        if self.control.role != "simulator":
            raise LabTopologyError(
                "VM1 must have role 'simulator'"
            )

        if self.practice.role != "practice":
            raise LabTopologyError(
                "VM2 must have role 'practice'"
            )

        if self.auxiliary.role not in {"rescue", "nfs", "remote"}:
            raise LabTopologyError(
                "VM3 must have role rescue, nfs or remote"
            )

        if not self.control.host or not self.practice.host:
            raise LabTopologyError(
                "Simulator and practice VM hosts are required"
            )

        return True

    def to_dict(self):
        return {
            "vm1": {
                "name": self.control.name,
                "role": self.control.role,
                "host": self.control.host,
                "user": self.control.user,
            },
            "vm2": {
                "name": self.practice.name,
                "role": self.practice.role,
                "host": self.practice.host,
                "user": self.practice.user,
            },
            "vm3": {
                "name": self.auxiliary.name,
                "role": self.auxiliary.role,
                "host": self.auxiliary.host,
                "user": self.auxiliary.user,
            },
        }
