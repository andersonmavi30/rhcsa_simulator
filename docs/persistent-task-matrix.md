# Persistent Task Matrix

The authoritative task metadata is:

- requires_persistence
- requires_reboot
- get_persistence_contract()
- validate_persistence()
- setup_environment()
- teardown_environment()

Run the audit with:

python -m pytest -q tests/unit/test_persistence_task_audit.py

The matrix is generated from the task registry to avoid stale documentation.
