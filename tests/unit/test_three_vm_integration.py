from unittest.mock import Mock, call

import pytest

from core.lab_topology import LabTopology, LabVM
from core.session_context import SessionContext
from core.vm_reboot import VMRebootController


pytestmark = pytest.mark.unit


def test_three_vm_persistence_workflow_is_ordered(tmp_path):
    topology = LabTopology(
        control=LabVM("vm1", "simulator", "192.0.2.10"),
        practice=LabVM("vm2", "practice", "192.0.2.20"),
        auxiliary=LabVM("vm3", "nfs", "192.0.2.30"),
    )
    topology.validate()

    context = SessionContext(
        mode="exam",
        session_id="three-vm-session",
        vm_id=topology.practice.name,
    )
    context.record_generated_task(
        "nfs_fstab_001",
        {"server": topology.auxiliary.host},
        vm_target=topology.practice.name,
    )
    checkpoint = context.save_recovery_checkpoint(tmp_path)

    assert checkpoint.endswith("three-vm-session.json")
    assert context.vm_target == "vm2"
    assert context.generated_tasks[0]["params"]["server"] == (
        "192.0.2.30"
    )

    controller = VMRebootController()
    controller.reboot_registered_vm = Mock(
        return_value={
            "success": True,
            "host": topology.practice.host,
        }
    )
    controller.wait_for_vm_ready = Mock(
        return_value={
            "success": True,
            "state": "validation_complete",
        }
    )

    reboot = controller.reboot_registered_vm(
        {
            "host": topology.practice.host,
            "user": topology.practice.user,
        },
        context=context,
    )
    ready = controller.wait_for_vm_ready(
        {
            "host": topology.practice.host,
            "user": topology.practice.user,
        }
    )

    assert reboot["success"] is True
    assert ready["success"] is True
    controller.reboot_registered_vm.assert_called_once()
    controller.wait_for_vm_ready.assert_called_once()

    restored = SessionContext.load_recovery_checkpoint(
        "three-vm-session",
        tmp_path,
    )
    assert restored.generated_tasks[0]["vm_target"] == "vm2"
