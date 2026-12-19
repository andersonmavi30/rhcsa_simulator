import pytest

from core.lab_topology import (
    LabTopology,
    LabTopologyError,
    LabVM,
)


pytestmark = pytest.mark.unit


def make_topology():
    return LabTopology(
        control=LabVM(
            name="vm1-simulator",
            role="simulator",
            host="192.0.2.10",
        ),
        practice=LabVM(
            name="vm2-rhel-practice",
            role="practice",
            host="192.0.2.20",
        ),
        auxiliary=LabVM(
            name="vm3-rescue-nfs",
            role="rescue",
            host="192.0.2.30",
        ),
    )


def test_three_vm_topology_is_valid():
    topology = make_topology()

    assert topology.validate() is True
    data = topology.to_dict()
    assert data["vm1"]["role"] == "simulator"
    assert data["vm2"]["role"] == "practice"
    assert data["vm3"]["role"] == "rescue"


def test_duplicate_hosts_are_rejected():
    topology = make_topology()
    topology = LabTopology(
        control=topology.control,
        practice=LabVM(
            name="vm2",
            role="practice",
            host="192.0.2.10",
        ),
        auxiliary=topology.auxiliary,
    )

    with pytest.raises(LabTopologyError, match="distinct hosts"):
        topology.validate()


def test_wrong_vm2_role_is_rejected():
    topology = make_topology()
    topology = LabTopology(
        control=topology.control,
        practice=LabVM(
            name="vm2",
            role="rescue",
            host="192.0.2.20",
        ),
        auxiliary=topology.auxiliary,
    )

    with pytest.raises(LabTopologyError, match="VM2"):
        topology.validate()


def test_invalid_vm3_role_is_rejected():
    topology = make_topology()
    topology = LabTopology(
        control=topology.control,
        practice=topology.practice,
        auxiliary=LabVM(
            name="vm3",
            role="simulator",
            host="192.0.2.30",
        ),
    )

    with pytest.raises(LabTopologyError, match="VM3"):
        topology.validate()


def test_vm2_is_the_only_practice_reboot_target():
    topology = make_topology()

    assert topology.practice.role == "practice"
    assert topology.control.role != "practice"
    assert topology.auxiliary.role != "practice"
