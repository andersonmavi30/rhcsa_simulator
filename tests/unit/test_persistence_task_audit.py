import pytest

from tasks.registry import TaskRegistry


pytestmark = pytest.mark.unit


PRIORITY_CATEGORIES = {
    "services",
    "systemd_timers",
    "firewall",
    "repos",
    "users_groups",
    "permissions",
    "selinux",
    "networking",
    "filesystems",
    "swap",
    "lvm",
    "journalctl",
}


@pytest.fixture(scope="module")
def persistent_tasks():
    TaskRegistry.initialize()
    tasks = []

    for category in TaskRegistry.get_all_categories():
        for task_class in TaskRegistry.get_tasks_by_category(category):
            task = task_class()
            if task.requires_persistence:
                tasks.append(task)

    return tasks


def test_all_persistent_tasks_have_valid_reboot_metadata(
    persistent_tasks,
):
    assert persistent_tasks

    for task in persistent_tasks:
        assert isinstance(task.requires_persistence, bool)
        assert isinstance(task.requires_reboot, bool)
        assert callable(task.validate)
        assert callable(task.validate_persistence)
        assert callable(task.setup_environment)
        assert callable(task.teardown_environment)


def test_all_persistent_tasks_expose_persistence_contract(
    persistent_tasks,
):
    for task in persistent_tasks:
        contract = task.get_persistence_contract()

        assert contract["task_id"] == task.id
        assert contract["requires_persistence"] is True
        assert contract["requires_reboot"] == task.requires_reboot
        assert contract["runtime_validator"] == "validate"
        assert contract["post_reboot_validator"] == (
            "validate_persistence"
        )
        assert isinstance(contract["persistence_checks"], list)
        assert "expected_state" in contract
        assert "setup_state" in contract
        assert "fault_state" in contract
        assert "device" in contract
        assert "vm_target" in contract


def test_priority_persistence_categories_are_covered(
    persistent_tasks,
):
    covered = {task.category for task in persistent_tasks}
    missing = sorted(PRIORITY_CATEGORIES - covered)

    assert not missing, (
        "Persistent priority categories without coverage: "
        + ", ".join(missing)
    )




def test_ssh_tasks_have_persistence_metadata_if_declared():
    ssh_tasks = TaskRegistry.get_tasks_by_category("ssh")

    for task_class in ssh_tasks:
        task = task_class()
        assert isinstance(task.requires_persistence, bool)
        assert isinstance(task.requires_reboot, bool)
        assert callable(task.validate)
        assert callable(task.validate_persistence)


def test_persistent_tasks_are_serializable(
    persistent_tasks,
):
    for task in persistent_tasks:
        data = task.to_dict()

        assert data["requires_persistence"] is True
        assert isinstance(data["requires_reboot"], bool)
        assert data["persistence_contract"]["task_id"] == task.id


def test_reboot_tasks_are_a_subset_of_persistent_tasks(
    persistent_tasks,
):
    persistent_ids = {task.id for task in persistent_tasks}

    for task in persistent_tasks:
        if task.requires_reboot:
            assert task.id in persistent_ids
            assert task.get_persistence_contract()[
                "persistence_class"
            ] == "persistent_with_reboot"
