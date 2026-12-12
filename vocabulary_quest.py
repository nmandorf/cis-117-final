# CIS 117 final project: learn vocabulary, take a quiz, and save the results.

import json
import sqlite3
import tkinter as tk
from pathlib import Path
from tkinter import simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from gemini_content import generate_lesson, generate_quiz


def setup_database(db):
    """Create tables for vocabulary lessons and quiz scores."""
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("""
        CREATE TABLE IF NOT EXISTS lessons (
            id INTEGER PRIMARY KEY, language TEXT NOT NULL,
            topic TEXT NOT NULL, entries TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS quiz_scores (
            id INTEGER PRIMARY KEY, lesson_id INTEGER REFERENCES lessons(id),
            correct INTEGER NOT NULL, total INTEGER NOT NULL
        )
    """)


class Window:
    """The Vocabulary Quest window."""

    def __init__(self, root, db):
        """Set up the language, topic, lesson buttons, and output box."""
        self.root = root
        self.db = db
        setup_database(db)
        root.title("Vocabulary Quest")

        languages = ["Danish", "Finnish", "French", "Norwegian", "Portuguese", "Spanish", "Swedish"]
        topics = ["Food", "Travel", "School", "Everyday conversations"]

        tk.Label(root, text="Language").grid(row=0, column=0)
        self.language = ttk.Combobox(root, values=languages)
        self.language.grid(row=0, column=1, sticky="ew")
        tk.Label(root, text="Topic").grid(row=1, column=0)
        self.topic = ttk.Combobox(root, values=topics)
        self.topic.grid(row=1, column=1, sticky="ew")

        tk.Button(root, text="Generate lesson", command=self.create_lesson).grid(row=0, column=2)
        self.quiz_button = tk.Button(root, text="Take quiz", command=self.take_quiz, state="disabled")
        self.quiz_button.grid(row=1, column=2)

        tk.Label(root, text="Saved lessons").grid(row=2, column=0)
        self.saved = ttk.Combobox(root, state="readonly")
        self.saved.grid(row=2, column=1, sticky="ew")
        tk.Button(root, text="Open lesson", command=self.open_lesson).grid(row=2, column=2)

        self.output = ScrolledText(root, width=60, height=18, wrap="word", state="disabled")
        self.output.grid(row=3, column=0, columnspan=3, sticky="nsew")
        root.columnconfigure(1, weight=1)
        root.rowconfigure(3, weight=1)
        self.load_lessons()

    def show(self, text):
        """Display text in the output box."""
        self.output.config(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", text)
        self.output.config(state="disabled")
        self.root.update_idletasks()

    def load_lessons(self, selected_id=None):
        """Fill the saved lessons menu and select a newly created lesson."""
        self.lessons = self.db.execute(
            "SELECT id, language, topic, entries FROM lessons ORDER BY id DESC"
        ).fetchall()
        names = []
        selected = 0
        for index, (lesson_id, language, topic, _) in enumerate(self.lessons):
            names.append(f"{language} - {topic} (#{lesson_id})")
            if lesson_id == selected_id:
                selected = index
        self.saved["values"] = names
        if names:
            self.saved.current(selected)

    def create_lesson(self):
        """Get ten words from Gemini and save them in SQLite."""
        language = self.language.get().strip()
        topic = self.topic.get().strip()
        if not language or not topic:
            self.show("Enter a language and a topic.")
            return

        self.quiz_button.config(state="disabled")
        self.show("Getting vocabulary from Gemini...")
        try:
            words = generate_lesson(language, topic)
            with self.db:
                lesson = self.db.execute(
                    "INSERT INTO lessons (language, topic, entries) VALUES (?, ?, ?)",
                    (language, topic, json.dumps(words, ensure_ascii=False)),
                )
            self.load_lessons(lesson.lastrowid)
            self.open_lesson()
        except (ValueError, OSError, sqlite3.Error) as error:
            self.show(str(error))

    def open_lesson(self):
        """Show the selected vocabulary and its saved quiz scores."""
        index = self.saved.current()
        if index == -1:
            self.show("No saved lessons yet.")
            return
        self.lesson_id, self.lesson_language, topic, entries = self.lessons[index]
        self.words = json.loads(entries)
        lines = [f"{self.lesson_language} - {topic}", ""]
        for number, word in enumerate(self.words, 1):
            lines.append(f"{number}. {word['word']} - {word['translation']}")
            lines.append(word["sentence"])
            lines.append(word["sentence_translation"])
            lines.append("")

        scores = self.db.execute(
            "SELECT correct, total FROM quiz_scores WHERE lesson_id = ? ORDER BY id DESC",
            (self.lesson_id,),
        ).fetchall()
        # Earlier lessons kept their scores in a table named results.
        if self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='results'").fetchone():
            scores += self.db.execute(
                "SELECT correct, attempts FROM results WHERE lesson_id = ? ORDER BY id DESC",
                (self.lesson_id,),
            ).fetchall()
        lines.append("Saved quiz scores")
        for correct, total in scores:
            lines.append(f"{correct}/{total}")
        if not scores:
            lines.append("No scores yet.")
        self.show("\n".join(lines))
        self.quiz_button.config(state="normal")

    def take_quiz(self):
        """Ask five questions, count correct answers, and save the score."""
        self.show("Getting quiz questions from Gemini...")
        try:
            questions = generate_quiz(self.lesson_language, self.words)
        except (ValueError, OSError) as error:
            self.show(str(error))
            return

        self.show(f"Fill in each blank in {self.lesson_language}.")
        score = 0
        answers = []
        for number, question in enumerate(questions, 1):
            prompt = f"{question['sentence']} ({question['translation']})"
            answer = simpledialog.askstring(f"Question {number} of {len(questions)}", prompt, parent=self.root)
            if answer is None:
                self.show("Quiz canceled.")
                return
            correct_word = question["word"]
            if answer.strip().casefold() == correct_word.casefold():
                score += 1
            answers.append(f"{number}. {question['sentence']}   {correct_word}")

        total = len(questions)
        result = f"Score: {score}/{total}\n\nCorrect answers\n" + "\n".join(answers)
        try:
            with self.db:
                self.db.execute(
                    "INSERT INTO quiz_scores (lesson_id, correct, total) VALUES (?, ?, ?)",
                    (self.lesson_id, score, total),
                )
        except sqlite3.Error as error:
            result += f"\n\nCould not save score: {error}"
        self.show(result)


if __name__ == "__main__":
    database = sqlite3.connect(Path(__file__).with_name("vocabulary_quest.sqlite3"))
    window = tk.Tk()
    Window(window, database)
    window.mainloop()
    database.close()
