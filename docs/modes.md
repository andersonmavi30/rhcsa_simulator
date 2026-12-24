# Simulator Modes Guide

All five modes share `core.execution_target.ExecutionTarget`, `core.session_context.SessionContext`, and `core.validator.ValidationEngine`.

| Mode | Uses VM2 | Uses VM3 | Reboot | Study Tracker | Cleanup |
| --- | --- | --- | --- | --- | --- |
| **Learn** | Yes (when practicing) | By task | No (never reboots) | Yes | Yes (`session_teardown` in `finally`) |
| **Practice** | Yes | By task | When authorized on VM2 | By config | Yes |
| **Adaptive** | Yes | By task | Simulated / policy-gated | Yes | Yes (per-task reset + `session_teardown`) |
| **Exam** | Yes | By task | Yes (policy-gated) | Not directly | Yes (`exam_clock.stop()` + global restore) |
| **Challenge** | Yes | By task | No (isolated) | Isolated | Yes |

## Learn (`--learn`)

Guided topic explanations, chapter/objective tracking (`StudyProgress`), and optional hands-on practice launched via `PracticeSession._run_practice_task()`. Cleanup runs in `finally`.

## Practice (`--practice CATEGORY`)

Select a category and practice interactively with task setup, baseline capture, validation, retry (preserving the same `execution_target`), and teardown.

## Adaptive (`--adaptive`)

SM-2 driven selection based on weak areas and history. Every task resolves a fresh `ExecutionTarget`, records `vm_id`, and resets practice disks after each iteration (`task_env.reset_after_task()`).

## Exam (`--exam [--progressive]`)

Balanced multi-domain mock exam with countdown timer (`core/exam_clock.py`), disk budgeting, per-task target assignment (`ExamSession._assign_execution_targets()`), persistence/reboot validation, and guaranteed clock stop on exit/`Ctrl+C`.

## Challenge (`--challenge`)

Original `challenge_only` multi-objective scenarios isolated from the official Exam bank, Exam checkpoints, and Study Tracker. Fault injection and restore run on the assigned target.
