"""Read-only registry export for the independent task-bank audit.

Run from the repository root: python -m scripts.export_task_audit
Does not generate or execute tasks, change the system, or access lab VMs.
"""
import ast
import csv
import inspect
import sys

from config import settings
from tasks.registry import TaskRegistry


def calls(function):
    import textwrap
    tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    return "; ".join(sorted({ast.unparse(node.func) for node in ast.walk(tree)
                             if isinstance(node, ast.Call)
                             and any(x in ast.unparse(node.func) for x in (
                                 "execute", "target_fs", "validate_", "get_", "_run", "_unit_has",
                                 "_repo_files", "_find", "_section", "_visibility", "_url_matches"
                             ))}))


def main():
    TaskRegistry.initialize()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["domain", "category", "task_id", "class", "source", "role",
                     "v9", "v10", "learn", "practice", "adaptive", "exam", "challenge",
                     "points", "setup", "fault", "persistence", "reboot",
                     "validation_calls", "negative_fixture", "disconnected_fixture",
                     "live_rhel_acceptance"])
    rows = []
    for cat in TaskRegistry.get_all_categories():
        for cls in TaskRegistry.get_tasks_by_category(cat):
            task = cls()
            versions = getattr(task, "exam_versions", None)
            in_scope = lambda version: settings.category_in_scope(cat, version) and (
                versions is None or version in versions)
            rows.append([task.exam_domain, cat, task.id, cls.__name__,
                         inspect.getsourcefile(cls).split("/tasks/")[-1],
                         task.get_execution_role(), in_scope(9), in_scope(10),
                         *(TaskRegistry._mode_allows(cls, mode) for mode in
                           ("learn", "practice", "adaptive", "exam", "challenge")),
                         task.points, task.has_setup, getattr(task, "has_fault_injection", False),
                         task.requires_persistence, task.requires_reboot, calls(cls.validate),
                         "test_every_task_generates_and_rejects_missing_evidence",
                         "test_every_task_rejects_disconnected_target",
                         "pending physical/virtual RHEL host"])
    writer.writerows(sorted(rows))


if __name__ == "__main__":
    main()
