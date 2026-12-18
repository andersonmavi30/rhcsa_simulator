import json

import pytest

from core.session_context import SessionContext


pytestmark = pytest.mark.unit


def test_checkpoint_preserves_session_and_active_state(tmp_path):
    context = SessionContext(
        mode="exam",
        session_id="session-2h2",
        vm_id="primary-vm",
        variant="standard",
    )
    context.vm_target = "primary-vm"
    context.start_task(
        task_id="net_static_ip_001",
        category="networking",
        objective="network_configuration",
        vm_id="primary-vm",
    )
    context.record_generated_task(
        "net_static_ip_001",
        {"ip": "192.0.2.10", "prefix": "24"},
        vm_target="primary-vm",
    )
    context.record_partial_result(
        "net_static_ip_001",
        {"passed": False, "score": 4, "max_score": 15},
    )
    context.set_time_remaining(4200)

    checkpoint = context.save_recovery_checkpoint(tmp_path)

    assert checkpoint.endswith("session-2h2.json")
    assert (tmp_path / "session-2h2.json").exists()

    restored = SessionContext.load_recovery_checkpoint(
        "session-2h2",
        tmp_path,
    )

    assert restored is not None
    assert restored.session_id == context.session_id
    assert restored.mode == "exam"
    assert restored.vm_target == "primary-vm"
    assert restored.current_task["task_id"] == "net_static_ip_001"
    assert restored.generated_tasks[0]["params"]["ip"] == "192.0.2.10"
    assert restored.partial_results["net_static_ip_001"]["score"] == 4
    assert restored.time_remaining_seconds == 4200


def test_generated_task_update_does_not_duplicate(tmp_path):
    context = SessionContext(
        mode="practice",
        session_id="session-dedupe",
    )

    context.record_generated_task(
        "task-001",
        {"user": "anderson"},
        vm_target="vm-a",
    )
    context.record_generated_task(
        "task-001",
        {"user": "anderson2"},
        vm_target="vm-b",
    )

    assert len(context.generated_tasks) == 1
    assert context.generated_tasks[0]["params"]["user"] == "anderson2"
    assert context.generated_tasks[0]["vm_target"] == "vm-b"


def test_checkpoint_write_is_valid_json(tmp_path):
    context = SessionContext(
        mode="adaptive",
        session_id="session-json",
    )

    checkpoint = context.save_recovery_checkpoint(tmp_path)
    payload = json.loads(
        (tmp_path / "session-json.json").read_text(encoding="utf-8")
    )

    assert checkpoint.endswith("session-json.json")
    assert payload["session_id"] == "session-json"
    assert payload["recovery"]["saved_at"]
    assert payload["recovery"]["time_remaining_seconds"] is None


def test_clear_checkpoint_is_idempotent(tmp_path):
    context = SessionContext(
        mode="practice",
        session_id="session-clear",
    )

    context.save_recovery_checkpoint(tmp_path)
    context.clear_recovery_checkpoint(tmp_path)
    context.clear_recovery_checkpoint(tmp_path)

    assert not (tmp_path / "session-clear.json").exists()


def test_missing_checkpoint_returns_none(tmp_path):
    restored = SessionContext.load_recovery_checkpoint(
        "does-not-exist",
        tmp_path,
    )

    assert restored is None
