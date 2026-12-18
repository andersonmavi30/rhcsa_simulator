import pytest

from core.session_context import SessionContext


pytestmark = pytest.mark.unit


def test_capture_baseline_stores_expected_state_and_resources():
    context = SessionContext(
        mode="exam",
        session_id="baseline-001",
        vm_id="primary-vm",
    )

    baseline = context.capture_baseline(
        task_id="svc_start_enable_001",
        original={"active": False, "enabled": False},
        expected={"active": True, "enabled": True},
        validation_commands=[
            "systemctl is-active httpd",
            "systemctl is-enabled httpd",
        ],
        services=["httpd"],
        networkmanager_connections=["practice-net"],
        mounts=["/etc/fstab"],
        lvm={"vg": "vgdata", "lv": "lvapp"},
        swap={"path": "/swapfile", "active": False},
        firewall={"zone": "public", "services": ["http"]},
        selinux={"mode": "enforcing"},
        timers=["backup.timer"],
        vm_target="primary-vm",
    )

    assert baseline["task_id"] == "svc_start_enable_001"
    assert baseline["original"]["active"] is False
    assert baseline["expected"]["enabled"] is True
    assert len(baseline["validation_commands"]) == 2
    assert baseline["services"] == ["httpd"]
    assert baseline["networkmanager_connections"] == ["practice-net"]
    assert baseline["mounts"] == ["/etc/fstab"]
    assert baseline["lvm"]["vg"] == "vgdata"
    assert baseline["swap"]["active"] is False
    assert baseline["firewall"]["zone"] == "public"
    assert baseline["selinux"]["mode"] == "enforcing"
    assert baseline["timers"] == ["backup.timer"]
    assert baseline["vm_target"] == "primary-vm"
    assert baseline["validate_after_reboot"] is True
    assert baseline["captured_at"]


def test_baseline_is_indexed_by_task_id_and_replaced_without_duplicates():
    context = SessionContext("practice")

    context.capture_baseline(
        "task-001",
        original={"value": 1},
        expected={"value": 2},
    )
    context.capture_baseline(
        "task-001",
        original={"value": 3},
        expected={"value": 4},
    )

    assert len(context.baselines) == 1
    assert context.baselines["task-001"]["expected"]["value"] == 4


def test_baseline_survives_checkpoint_recovery(tmp_path):
    context = SessionContext(
        mode="practice",
        session_id="baseline-recovery",
    )
    context.capture_baseline(
        "task-002",
        original={"enabled": False},
        expected={"enabled": True},
        validation_commands=["systemctl is-enabled demo.service"],
        services=["demo.service"],
    )

    context.save_recovery_checkpoint(tmp_path)
    restored = SessionContext.load_recovery_checkpoint(
        "baseline-recovery",
        tmp_path,
    )

    assert restored.baselines["task-002"]["original"]["enabled"] is False
    assert restored.baselines["task-002"]["expected"]["enabled"] is True
    assert restored.baselines["task-002"]["services"] == ["demo.service"]
