import sqlite3

from core import learn, study_progress


def test_display_topic_records_chapter_and_objective(tmp_path, monkeypatch):
    category = "sample_category"
    db_path = tmp_path / "progress.sqlite"
    topic = {
        "name": "Sample topic",
        "explanation": "A topic for testing study progress.",
        "commands": [],
        "common_mistakes": [],
        "exam_tricks": [],
    }

    monkeypatch.setattr(study_progress.settings, "DB_PATH", db_path)
    monkeypatch.setattr(learn.ContentRegistry, "get_topic", {category: topic}.__getitem__)
    monkeypatch.setattr(
        learn.ContentRegistry,
        "get_study_metadata",
        lambda _: {
            "sander_chapters": [3],
            "study_objectives": ["sample_objective"],
        },
    )
    monkeypatch.setattr(study_progress, "get_chapters_for_category", {category: [3]}.__getitem__)
    monkeypatch.setattr(study_progress, "get_objectives_for_category", {category: ["sample_objective"]}.__getitem__)

    mode = learn.LearnMode()
    monkeypatch.setattr(mode, "_show_study_metadata", lambda *_: None)
    monkeypatch.setattr(learn.fmt, "clear_screen", lambda: None)
    monkeypatch.setattr("builtins.input", lambda _: "B")

    mode._display_topic(category)

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT kind, value, category, visits FROM study_progress"
        ).fetchall()

    assert sorted(rows) == [
        ("chapter", "3", category, 1),
        ("objective", "sample_objective", category, 1),
    ]

    assert mode.context.mode == "learn"
    assert len(mode.context.task_history) == 1
    assert mode.context.task_history[0]["task_id"] == (
        f"learn:{category}"
    )
    assert mode.context.task_history[0]["result"]["passed"] is True
    assert mode.context.unlocked_chapters == [3]
    assert mode.context.studied_objectives == ["sample_objective"]
