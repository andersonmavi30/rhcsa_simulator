from unittest.mock import Mock

import pytest

from core.recovery_cleanup import (
    CleanupBlockedError,
    RecoveryCleanup,
)


pytestmark = pytest.mark.unit


def make_task():
    task = Mock()
    task.id = "svc_start_enable_001"
    task.teardown_environment.return_value = True
    return task


def test_cleanup_is_blocked_before_post_reboot_validation():
    task = make_task()

    with pytest.raises(CleanupBlockedError, match="post-reboot"):
        RecoveryCleanup().cleanup(
            task,
            post_reboot_validation_complete=False,
        )

    task.teardown_environment.assert_not_called()


def test_cleanup_restores_environment_and_clears_checkpoint():
    task = make_task()
    context = Mock()

    result = RecoveryCleanup().cleanup(
        task,
        context=context,
        post_reboot_validation_complete=True,
    )

    assert result.success is True
    assert result.state == "completed_clean"
    assert "task environment restored" in result.actions
    assert "recovery checkpoint cleared" in result.actions
    task.teardown_environment.assert_called_once()
    context.clear_recovery_checkpoint.assert_called_once()


def test_abort_performs_cleanup_after_validation():
    task = make_task()

    result = RecoveryCleanup().cleanup(
        task,
        post_reboot_validation_complete=True,
        abort=True,
    )

    assert result.success is True
    assert result.state == "aborted_clean"


def test_cleanup_reports_task_cleanup_failure():
    task = make_task()
    task.teardown_environment.side_effect = RuntimeError(
        "restore failed"
    )

    result = RecoveryCleanup().cleanup(
        task,
        post_reboot_validation_complete=True,
    )

    assert result.success is False
    assert result.state == "completed_clean"
    assert any("task cleanup failed" in error for error in result.errors)


def test_cleanup_result_is_serializable():
    task = make_task()

    result = RecoveryCleanup().cleanup(
        task,
        post_reboot_validation_complete=True,
    )
    data = result.to_dict()

    assert data["task_id"] == "svc_start_enable_001"
    assert data["success"] is True
    assert isinstance(data["actions"], list)
    assert isinstance(data["errors"], list)
