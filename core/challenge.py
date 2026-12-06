"""
Challenge mode for RHCSA Simulator.

Runs original challenge_only tasks that require transfer, diagnosis,
and combined objective solving.
"""

from core.practice import PracticeSession
from core.session_context import SessionContext
from core.results_db import get_results_db
from tasks.registry import TaskRegistry
from core import task_env
from utils import formatters as fmt


class ChallengeSession(PracticeSession):
    """Session for original challenge-only scenarios."""

    def __init__(self, gui_port=None, gui_bind="0.0.0.0", context=None):
        super().__init__(
            gui_port=gui_port,
            gui_bind=gui_bind,
            context=context or SessionContext(mode="challenge"),
            variant="challenge",
        )

    def start(self):
        """Start a Challenge session."""
        TaskRegistry.initialize()

        from utils.helpers import select_task_count

        print(fmt.bold("\nChallenge mode"))
        print(
            fmt.info(
                "Scenarios combine RHCSA objectives and require diagnosis "
                "or transfer of known skills."
            )
        )

        task_count = select_task_count(
            default=self.task_count,
        )

        tasks = TaskRegistry.get_challenge_tasks(
            count=task_count,
        )

        if not tasks:
            print(
                fmt.error(
                    "No Challenge tasks are available yet. "
                    "The challenge bank is still being built."
                )
            )
            return

        self.tasks = tasks

        from core import task_gui

        self.panel = task_gui.open_panel(
            self.tasks,
            self.gui_port,
            self.gui_bind,
        )

        print(fmt.dim("Preparing a clean Challenge environment..."))
        task_env.prepare_session(tasks)

        try:
            for index, task in enumerate(tasks, 1):
                self._run_practice_task(task, index, len(tasks))

            print(fmt.success("\nChallenge session complete!"))

        except StopIteration:
            print(fmt.info("\nChallenge session ended early."))

        finally:
            task_env.session_teardown(tasks)

            if self.context.current_task is not None:
                self.context.finish_task(passed=False)

            self.context.finish_session()
            get_results_db().save_session_context(self.context)
            task_gui.close_panel(self.panel)
            self.panel = None


def run_challenge_mode(gui_port=None, gui_bind="0.0.0.0"):
    """Run Challenge mode."""
    session = ChallengeSession(
        gui_port=gui_port,
        gui_bind=gui_bind,
    )
    session.start()
