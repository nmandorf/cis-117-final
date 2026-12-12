# CIS 117 final project: generate vocabulary and quiz questions with Gemini.

import json
import os
import subprocess
import sys
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen


def _api_key():
    """Get the Gemini key from the environment or the learner's saved settings."""
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        key = os.environ.get(name, "").strip()
        if key:
            return key

    if sys.platform == "darwin":
        result = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-s", "VocabularyQuest.Gemini",
             "-a", "GeminiAPI", "-w"], capture_output=True, text=True,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    else:
        if sys.platform == "win32":
            folder = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        else:
            folder = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        key_file = folder / "VocabularyQuest" / "gemini.key"
        if key_file.is_file():
            return key_file.read_text(encoding="utf-8").strip()
    raise ValueError("Set GEMINI_API_KEY to your Gemini API key.")


def _ask_gemini(prompt, count, fields):
    """Request a JSON list and check each item has the fields the app uses."""
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    prompt += "\nReturn a JSON array. Each item must have these text fields: " + ", ".join(fields)
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"}}
    request = Request(url, data=json.dumps(body).encode("utf-8"),
                      headers={"Content-Type": "application/json", "x-goog-api-key": _api_key()})
    try:
        with urlopen(request, timeout=90) as response:
            reply = json.load(response)
        parts = reply["candidates"][0]["content"]["parts"]
        text = ""
        for part in parts:
            if "text" in part and not part.get("thought"):
                text += part["text"]
        items = json.loads(text)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise ValueError("Gemini returned an unreadable response. Try again.") from error
    except HTTPException as error:
        raise OSError("The connection to Gemini was interrupted. Try again.") from error

    if not isinstance(items, list) or len(items) != count:
        raise ValueError(f"Gemini must return {count} items. Try again.")
    words = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Gemini returned an incomplete item. Try again.")
        for field in fields:
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Gemini left out {field}. Try again.")
            item[field] = value.strip()
        word = item["word"].casefold()
        if word in words:
            raise ValueError("Gemini repeated a word. Try again.")
        words.add(word)
    return items


def generate_lesson(language, topic):
    """Get ten words with English translations and example sentences."""
    prompt = (f"Teach ten different {language} words about {topic}. For each word, give its English "
              f"translation, an example sentence using the word in {language}, and the English "
              "translation of that sentence. Include all required accent marks.")
    return _ask_gemini(prompt, 10, ["word", "translation", "sentence", "sentence_translation"])


def generate_quiz(language, entries):
    """Get five fill-in-the-blank questions and add the English hint for each answer."""
    meanings = {}
    for entry in entries:
        meanings[entry["word"]] = entry["translation"]
    prompt = (f"Choose five different words from this {language} vocabulary: "
              f"{json.dumps(meanings, ensure_ascii=False)}. Write one sentence in {language} for "
              "each word. Replace the word with one blank (____). Give the exact lesson word "
              "that fits the blank, including all required accent marks.")
    questions = _ask_gemini(prompt, 5, ["sentence", "word"])
    for question in questions:
        word = question["word"]
        sentence = question["sentence"]
        if word not in meanings or sentence.count("_") != 4 or "____" not in sentence:
            raise ValueError("A quiz question is missing its blank or its lesson word. Try again.")
        question["translation"] = meanings[word]
    return questions
