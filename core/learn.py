"""
Learn Mode v4.0.0 - Domain-based learning with SM-2 spaced repetition.
UI dispatcher that loads content from core.content modules.
"""

import logging

from utils import formatters as fmt
from core.content import ContentRegistry
from core.study_progress import get_study_progress
from core.session_context import SessionContext
from config.exam_objectives import get_objectives


logger = logging.getLogger(__name__)


class LearnMode:
    """Domain-based learn mode with SM-2 indicators and practice integration."""

    def __init__(self, gui_port=None, gui_bind="0.0.0.0", context=None):
        self._db = None
        self.context = context or SessionContext(mode="learn")
        self.gui_port = gui_port
        self.gui_bind = gui_bind

    @property
    def db(self):
        if self._db is None:
            try:
                from core.results_db import get_results_db

                self._db = get_results_db()
            except Exception:
                self._db = None
        return self._db

    def _get_weak_categories(self):
        """Get set of weak category names."""
        if not self.db:
            return set()

        try:
            return {
                row["category"]
                for row in self.db.get_weak_categories(0.7)
            }
        except Exception:
            return set()

    def _get_due_categories(self):
        """Get set of categories due for spaced repetition."""
        if not self.db:
            return set()

        try:
            return {
                row["category"]
                for row in self.db.get_due_categories()
            }
        except Exception:
            return set()

    def _format_sm2_indicator(self, categories, weak_cats, due_cats):
        """Build SM-2 indicator string."""
        if any(category in weak_cats for category in categories):
            return f" {fmt.error('[WEAK AREA]')}"

        if any(category in due_cats for category in categories):
            return f" {fmt.warning('[DUE FOR REVIEW]')}"

        return ""

    def start(self):
        """Start learn mode."""
        ContentRegistry.initialize()
        weak_cats = self._get_weak_categories()
        due_cats = self._get_due_categories()

        while True:
            fmt.clear_screen()

            from config import settings

            exam_objectives = get_objectives()
            fmt.print_header(
                f"LEARN MODE - EX200 v{settings.get_exam_version()} "
                "Exam Domains"
            )
            print()

            for domain_num in sorted(exam_objectives.keys()):
                domain = exam_objectives[domain_num]
                categories = ContentRegistry.get_categories_for_domain(
                    domain_num
                )
                indicator = self._format_sm2_indicator(
                    categories,
                    weak_cats,
                    due_cats,
                )

                fmt.print_menu_option(
                    domain_num,
                    (
                        f"{domain['name']} "
                        f"({domain['weight']}% weight, "
                        f"{len(categories)} topics){indicator}"
                    ),
                )

            print()
            fmt.print_menu_option("Q", "Back to Main Menu")

            max_domain = max(exam_objectives.keys())
            choice = input(
                f"\nSelect domain (1-{max_domain} or Q): "
            ).strip()

            if choice.lower() == "q":
                return

            try:
                domain_num = int(choice)

                if domain_num in exam_objectives:
                    self._show_domain_topics(
                        domain_num,
                        weak_cats,
                        due_cats,
                    )
                else:
                    print(
                        fmt.error(
                            f"Invalid selection. Choose 1-{max_domain}."
                        )
                    )
                    input("Press Enter to continue...")
            except ValueError:
                print(fmt.error("Please enter a number or Q"))
                input("Press Enter to continue...")

    def _show_domain_topics(self, domain_num, weak_cats, due_cats):
        """Show topics within a domain."""
        domain = get_objectives()[domain_num]
        categories = ContentRegistry.get_categories_for_domain(domain_num)

        if not categories:
            print(fmt.warning("No content available for this domain yet."))
            input("Press Enter to continue...")
            return

        while True:
            fmt.clear_screen()
            fmt.print_header(
                f"Domain {domain_num}: "
                f"{domain['name']} ({domain['weight']}%)"
            )
            print()

            print(fmt.bold("Exam Objectives:"))
            for objective in domain["objectives"]:
                print(f"  - {objective}")
            print()

            print(fmt.bold("Topics:"))
            for index, category in enumerate(categories, 1):
                topic = ContentRegistry.get_topic(category)

                if not topic:
                    continue

                indicator = ""
                if category in weak_cats:
                    indicator = f" {fmt.error('[WEAK AREA]')}"
                elif category in due_cats:
                    indicator = f" {fmt.warning('[DUE FOR REVIEW]')}"

                stats = self._get_category_stats(category)
                fmt.print_menu_option(
                    index,
                    f"{topic['name']}{indicator}{stats}",
                )

            print()
            fmt.print_menu_option("B", "Back to domains")

            choice = input(
                "\nSelect topic (number or B): "
            ).strip()

            if choice.lower() == "b":
                return

            try:
                index = int(choice) - 1

                if 0 <= index < len(categories):
                    self._display_topic(categories[index])
                else:
                    print(fmt.error("Invalid selection"))
                    input("Press Enter to continue...")
            except ValueError:
                print(fmt.error("Please enter a number or B"))

    def _get_category_stats(self, category):
        """Get a brief stats string for a category."""
        if not self.db:
            return ""

        try:
            stats = self.db.get_category_stats(category)

            if stats and stats["attempts"] > 0:
                percentage = int(stats["success_rate"] * 100)
                attempts = stats["attempts"]
                return (
                    f" {fmt.dim(f'({percentage}% in {attempts} attempts)')}"
                )
        except Exception:
            pass

        return ""

    def _show_study_metadata(self, category, topic):
        """Display study metadata."""
        metadata = ContentRegistry.get_study_metadata(category) or topic

        print(fmt.bold("STUDY MAP:"))
        print(f"  Study ID: {metadata.get('study_id', category)}")

        domain = metadata.get("domain")
        domain_name = metadata.get("domain_name")

        if domain and domain_name:
            print(f"  Exam domain: {domain} - {domain_name}")
        elif domain:
            print(f"  Exam domain: {domain}")

        sources = metadata.get("content_sources", [])
        if sources:
            print("  Sources:")
            for source in sources:
                print(f"    - {source}")

        chapters = metadata.get("sander_chapters", [])
        chapter_titles = metadata.get("sander_chapter_titles", [])

        if chapters:
            print("  Sander van Vugt chapters:")
            for chapter, title in zip(chapters, chapter_titles):
                print(f"    - Chapter {chapter}: {title}")

        objectives = metadata.get("official_objectives", [])
        if objectives:
            print("  Official objectives:")
            for objective in objectives:
                print(f"    - {objective}")

        print()
        return metadata

    @staticmethod
    def _mark_topic_studied(category):
        """Persist chapters and objectives for the completed topic."""
        try:
            get_study_progress().mark_category_studied(category)
            logger.info(
                "Study progress recorded for category: %s",
                category,
            )
        except Exception as exc:
            logger.warning(
                "Could not record study progress for %s: %s",
                category,
                exc,
            )

    def _display_topic(self, category):
        """Display learning content for a topic."""
        topic = ContentRegistry.get_topic(category)

        if not topic:
            print(fmt.error(f"No content found for '{category}'"))
            input("Press Enter to continue...")
            return

        fmt.clear_screen()
        fmt.print_header(f"LEARN: {topic['name']}")
        print()

        metadata = ContentRegistry.get_study_metadata(category) or topic
        self._show_study_metadata(category, topic)
        self.context.start_task(
            task_id=f"learn:{category}",
            category=category,
            task_source="learn_content",
        )

        print(fmt.bold("CONCEPT OVERVIEW:"))
        print(topic["explanation"].strip())
        print()

        print(fmt.bold("ESSENTIAL COMMANDS:"))
        print("=" * 70)

        for command in topic["commands"]:
            print()
            print(fmt.success(f"  {command['name']}"))
            print()
            print(fmt.bold("  Syntax:"))
            print(f"    {fmt.info(command['syntax'])}")
            print()
            print(fmt.bold("  Example:"))

            for line in command["example"].split("\n"):
                print(f"    $ {line}")

            print()
            print(fmt.bold("  Flags:"))

            for flag, description in command["flags"].items():
                print(
                    f"    {fmt.warning(flag):20} -> {description}"
                )

            print()

        print("=" * 70)
        print(fmt.bold("COMMON MISTAKES:"))

        for index, mistake in enumerate(
            topic["common_mistakes"],
            1,
        ):
            print(f"  {index}. {fmt.error('X')} {mistake}")

        print()
        print(fmt.bold("EXAM TIPS:"))

        for index, trick in enumerate(topic["exam_tricks"], 1):
            print(f"  {index}. {fmt.warning('!')} {trick}")

        # The topic was fully displayed, so record it as studied.
        self._mark_topic_studied(category)

        for chapter in metadata.get("sander_chapters", []):
            self.context.unlock_chapter(chapter)
        for objective in metadata.get("study_objectives", []):
            self.context.mark_objective_studied(objective)

        self.context.finish_task(
            passed=True,
            score=1,
            max_score=1,
        )

        print()
        print("=" * 70)

        choice = (
            input(
                "\n[P] Practice this topic  "
                "[B] Back to topics  "
                "[Q] Main menu: "
            )
            .strip()
            .lower()
        )

        if choice == "p":
            self._launch_practice(category)
        elif choice == "q":
            return

    def _launch_practice(self, category):
        """Launch practice tasks for a category."""
        try:
            from tasks.registry import TaskRegistry

            TaskRegistry.initialize()

            tasks = TaskRegistry.get_practice_tasks(
                category,
                "exam",
                3,
            )

            if not tasks:
                tasks = TaskRegistry.get_practice_tasks(
                    category,
                    None,
                    3,
                )

            if not tasks:
                print(
                    fmt.warning(
                        "No practice tasks available for this topic yet."
                    )
                )
                input("Press Enter to continue...")
                return

            from core.practice import PracticeSession
            from core import task_gui

            session = PracticeSession(
                gui_port=self.gui_port,
                gui_bind=self.gui_bind,
            )
            session.category = category
            session.difficulty = "exam"
            session.task_count = len(tasks)
            session.tasks = tasks

            session.panel = task_gui.open_panel(
                tasks,
                self.gui_port,
                self.gui_bind,
            )

            try:
                for index, task in enumerate(tasks, 1):
                    session._run_practice_task(
                        task,
                        index,
                        len(tasks),
                    )
            finally:
                from core import task_env

                task_env.session_teardown(tasks, verbose=False)
                task_gui.close_panel(session.panel)

        except ImportError as exc:
            logger.warning(
                "Could not launch practice: %s",
                exc,
            )
            print(fmt.warning("Practice mode not available."))
            input("Press Enter to continue...")

        except Exception as exc:
            logger.error("Practice error: %s", exc)
            print(fmt.error(f"Error launching practice: {exc}"))
            input("Press Enter to continue...")


def run_learn_mode(
    category=None,
    gui_port=None,
    gui_bind="0.0.0.0",
):
    """Run learn mode."""
    mode = LearnMode(
        gui_port=gui_port,
        gui_bind=gui_bind,
    )

    try:
        if category:
            mode._display_topic(category)
        else:
            mode.start()
    finally:
        mode.context.finish_session()
