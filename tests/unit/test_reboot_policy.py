import pytest

from core.reboot_policy import (
    RebootPolicy,
    RebootPolicyError,
)


pytestmark = pytest.mark.unit


def test_learn_never_reboots():
    policy = RebootPolicy("learn")

    assert policy.allows_real_reboot() is False
    assert policy.learn_is_non_destructive() is True
    assert policy.should_validate_persistence() is False

    with pytest.raises(RebootPolicyError, match="never reboots"):
        policy.require_reboot_target()


def test_practice_requires_authorized_vm():
    policy = RebootPolicy("practice")

    assert policy.allows_real_reboot(False) is False
    assert policy.allows_real_reboot(True) is True
    assert policy.should_validate_persistence() is True

    with pytest.raises(RebootPolicyError, match="authorized VM"):
        policy.require_reboot_target()


def test_adaptive_preserves_post_reboot_result():
    policy = RebootPolicy("adaptive")

    assert policy.should_validate_persistence() is True
    assert policy.preserves_post_reboot_result() is True
    assert policy.should_validate_at_end() is False
    assert policy.require_reboot_target("vm2") is True


def test_exam_validates_persistence_at_end():
    policy = RebootPolicy("exam")

    assert policy.should_validate_persistence() is True
    assert policy.should_validate_at_end() is True
    assert policy.preserves_post_reboot_result() is True
    assert policy.require_reboot_target("vm2") is True


def test_challenge_is_isolated():
    policy = RebootPolicy("challenge")

    assert policy.challenge_isolated() is True
    assert policy.should_validate_persistence() is False
    assert policy.allows_real_reboot() is False


def test_invalid_mode_is_rejected():
    with pytest.raises(RebootPolicyError, match="Unsupported mode"):
        RebootPolicy("unknown")


def test_policy_description_is_serializable():
    description = RebootPolicy("exam").describe()

    assert description["mode"] == "exam"
    assert description["validate_persistence"] is True
    assert description["validate_at_end"] is True
    assert description["preserve_post_reboot_result"] is True
