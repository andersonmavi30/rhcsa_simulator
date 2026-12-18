from types import SimpleNamespace

import pytest

from core.post_reboot_validator import PostRebootValidator


pytestmark = pytest.mark.unit


def task(passed=True, score=8):
    return SimpleNamespace(
        id="svc_start_enable_001",
        points=8,
        validate_persistence=lambda: SimpleNamespace(
            passed=passed,
            score=score if passed else 0,
        ),
    )


def runtime(passed=True, score=8):
    return SimpleNamespace(
        passed=passed,
        score=score if passed else 0,
    )


def test_runtime_and_persistence_pass_independently():
    result = PostRebootValidator().validate(
        task(),
        runtime(),
        baseline={"expected": {"active": True}},
    )

    assert result.passed is True
    assert result.status == "pass"
    assert result.runtime_score == 8
    assert result.persistent_score == 8
    assert result.score == 16
    assert "Runtime: PASS" in result.message
    assert "Persistent configuration: PASS" in result.message


def test_runtime_pass_but_configuration_lost():
    result = PostRebootValidator().validate(
        task(passed=False),
        runtime(passed=True),
        baseline={"expected": {"enabled": True}},
    )

    assert result.passed is False
    assert result.status == "configuration_lost"
    assert result.runtime_score == 8
    assert result.persistent_score == 0
    assert "runtime" in result.message.lower()
    assert "perdió" in result.message.lower()


def test_service_not_started_is_distinguished():
    result = PostRebootValidator().validate(
        task(passed=False),
        runtime(passed=True),
        baseline={"services": ["httpd"]},
    )

    assert result.status == "service_not_started"
    assert result.passed is False


def test_vm_unavailable_is_distinguished():
    result = PostRebootValidator().validate(
        task(),
        runtime(),
        baseline={},
        vm_ready=False,
    )

    assert result.passed is False
    assert result.status == "vm_unavailable"
    assert result.persistent_score == 0
    assert "VM no disponible" in result.message


def test_post_reboot_exception_is_reported():
    failing_task = SimpleNamespace(
        id="task-error",
        points=5,
        validate_persistence=lambda: (_ for _ in ()).throw(
            RuntimeError("validation failed")
        ),
    )

    result = PostRebootValidator().validate(
        failing_task,
        runtime(passed=True, score=5),
        baseline={},
    )

    assert result.status == "configuration_lost"
    assert result.persistent_passed is False
    assert "validation failed" in result.message


def test_result_serializes_clear_independent_scores():
    result = PostRebootValidator().validate(
        task(),
        runtime(),
        baseline={},
    )
    data = result.to_dict()

    assert data["runtime_passed"] is True
    assert data["persistent_passed"] is True
    assert data["runtime_score"] == 8
    assert data["persistent_score"] == 8
    assert data["score"] == 16
    assert data["max_score"] == 16
    assert data["checks"][0]["name"] == "runtime"
