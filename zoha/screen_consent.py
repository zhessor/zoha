"""
Consent for the screen agent: pictures of the user's screen leave this PC only after a spoken yes.

The yes is kept in data/screen_consent.json together with WHO gets the pictures, so switching to another AI company
asks again. A "no" is not stored: the next screen task simply asks again. "Zoha, stop sharing my screen" withdraws it,
drops any waiting screen question and stops a running task. Models that run on this PC need no consent.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from .config import DATA_DIR

log = logging.getLogger("zoha.screen_consent")
NAMES = {"gemini": "Google Gemini", "gemini-computer-use": "Google Gemini", "openrouter": "OpenRouter", "openai": "OpenAI",
         "anthropic": "Anthropic"}


def _file() -> Path:
    return DATA_DIR / "screen_consent.json"


def vendor(provider: str) -> str:
    return (provider or "").split(":", 1)[0].strip().lower()


def stays_on_pc(provider: str) -> bool:
    """Ollama on this PC and Freefall's scripted test model. Ollama's ':cloud' / '-cloud' models do leave the PC."""
    return vendor(provider) in ("ollama", "fake") and not provider.strip().lower().endswith("cloud")


def recipient(provider: str) -> str:
    return NAMES.get(vendor(provider), vendor(provider) or "the AI model")


def given(provider: str) -> bool:
    if stays_on_pc(provider):
        return True
    try:
        saved = json.loads(_file().read_text(encoding="utf-8"))
        return saved.get("vendor") == vendor(provider)
    except Exception:  # noqa: BLE001 - missing or damaged file means no consent
        return False


def give(provider: str) -> None:
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps({"vendor": vendor(provider), "when": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")


def question(provider: str) -> str:
    return (f"To work on your screen, I need to send pictures of it to {recipient(provider)}. "
            "I'll remember a yes until you say: stop sharing my screen.")


def withdraw() -> str:
    """Forget the consent, drop a waiting screen question and stop a running screen task."""
    from . import confirm, freefall_bridge

    try:
        _file().write_text("{}", encoding="utf-8") if _file().exists() else None
    except OSError:
        log.exception("could not clear the screen consent")
        return "Error: I couldn't save that. Delete data/screen_consent.json to be sure."
    p = confirm.pending()
    if p and str(p.get("kind", "")).startswith("screen_"):
        confirm.cancel()
    stopped = freefall_bridge.stop_job()
    return ("Okay, I stopped the screen task and I won't" if stopped else "Okay, I won't") + " look at your screen again until you agree."
