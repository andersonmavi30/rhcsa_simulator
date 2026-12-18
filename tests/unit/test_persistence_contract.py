import pytest

from tasks.base import SimpleTask


pytestmark = pytest.mark.unit


def make_task(**kwargs):
    return SimpleTask(
        id=kwargs.pop("id", "persist-001"),
        category=kwargs.pop("category", "lvm"),
        difficulty="exam",
        points=10,
        **kwargs,
    )


def test_runtime_only_contract():
    task = make_task()

    contract = task.get_persistence_contract()

    assert contract["task_id"] == "persist-001"
    assert contract["persistence_class"] == "runtime_only"
    assert contract["requires_persistence"] is False
    assert contract["requires_reboot"] is False
    assert contract["runtime_validator"] == "validate"
    assert contract["post_reboot_validator"] == "validate_persistence"


def test_persistent_without_reboot_contract():
    task = make_task()
    task.requires_persistence = True
    task.persistence_checks = ["profile_exists", "configuration_persistent"]

    contract = task.get_persistence_contract(
        session_id="session-001",
        expected_state={"path": "/etc/example.conf"},
        score_before_reboot=8,
        setup_state={"prepared": True},
        fault_state={"injected": False},
        device="/dev/sdb",
        vm_target="primary",
    )

    assert contract["persistence_class"] == "persistent_without_reboot"
    assert contract["requires_persistence"] is True
    assert contract["requires_reboot"] is False
    assert contract["session_id"] == "session-001"
    assert contract["expected_state"] == {"path": "/etc/example.conf"}
    assert contract["score_before_reboot"] == 8
    assert contract["setup_state"] == {"prepared": True}
    assert contract["fault_state"] == {"injected": False}
    assert contract["device"] == "/dev/sdb"
    assert contract["vm_target"] == "primary"
    assert contract["persistence_checks"] == [
        "profile_exists",
        "configuration_persistent",
    ]


def test_persistent_with_reboot_contract():
    task = make_task()
    task.requires_persistence = True
    task.requires_reboot = True

    contract = task.get_persistence_contract()

    assert contract["persistence_class"] == "persistent_with_reboot"
    assert contract["requires_persistence"] is True
    assert contract["requires_reboot"] is True


def test_remote_contract_takes_precedence():
    task = make_task()
    task.requires_persistence = True
    task.requires_lab_machine = True

    contract = task.get_persistence_contract(vm_target="auxiliary-1")

    assert contract["persistence_class"] == "remote"
    assert contract["requires_lab_machine"] is True
    assert contract["vm_target"] == "auxiliary-1"


def test_to_dict_exposes_persistence_metadata():
    task = make_task()
    task.requires_persistence = True
    task.requires_reboot = True

    data = task.to_dict()

    assert data["requires_persistence"] is True
    assert data["requires_reboot"] is True
    assert "persistence_checks" in data
    assert data["persistence_contract"]["task_id"] == task.id
    assert data["persistence_contract"]["persistence_class"] == (
        "persistent_with_reboot"
    )
