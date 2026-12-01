import sys
from unittest.mock import patch

import pytest

from rhcsa_simulator import main


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        (["--exam"], False),
        (["--exam", "--progressive"], True),
    ],
    ids=["normal-exam", "progressive-exam"],
)
def test_cli_passes_progressive_to_exam(monkeypatch, flags, expected):
    monkeypatch.setattr(sys, "argv", ["rhcsa_simulator.py", *flags])

    with (
        patch("utils.helpers.require_root"),
        patch("core.exam.run_exam_mode") as mock_exam,
    ):
        assert main() == 0

    mock_exam.assert_called_once()
    assert mock_exam.call_args.kwargs["progressive"] is expected
