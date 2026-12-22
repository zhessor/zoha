"""
Bridge to the Freefall screen agent (https://github.com/walidboulanouar/freefall, MIT).

Freefall is NOT part of Zoha's code. scripts/install_freefall.ps1 installs the commit pinned in
helpers/freefall.lock.json into its own venv at .helpers/freefall/venv, and this module runs its CLI.

Two ways to run it:
- dry run (`run_task` / `dry_run`): Freefall looks at the screen and plans every click and key, but injects nothing.
- live (`start_live`): only ever started by Zoha's ask-first gate after the user's clear yes. It runs in the
  background with `--live --yes-live` (Zoha's spoken yes replaces Freefall's "type live" prompt). Freefall's own
  risky-step questions ("[confirm] ... Run it? [y/N]") are kept: each one becomes a spoken yes/no question, and
  anything but a clear yes answers "n". `--no-confirm` is never passed. `stop_job` ends it at once.
"""

from __future__ import annotations

import codecs
import logging
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Mapping, Optional, Tuple

from .screen_view import StepTracker

log = logging.getLogger("zoha.freefall")
ROOT = Path(__file__).resolve().parent.parent
HELPER_DIR = ROOT / ".helpers" / "freefall"
INSTALL_HINT = "powershell -ExecutionPolicy Bypass -File scripts\\install_freefall.ps1"
MAX_REPLY = 300
PROMPT_WINDOW = 55          # after this Zoha answers "no" herself; Freefall gives up at 60 and its input would get stuck
WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WIN else 0
BUSY = "I'm already doing a screen task. Say 'Zoha, stop' to stop it, or wait for it to finish."

_busy = threading.Lock()     # one Freefall at a time, dry or live
_job: Optional["LiveJob"] = None
_CMD = re.compile(r"\]\s*cmd\s+\d+\.\d+\s+(\w+)[ \t]*(.*)$", re.M)
_RESULT = re.compile(r"\]\s*result:\s*(done|error|stopped|\w+)\b[^:\[]*(?::\s*(.*)|\[(.*)\])?\s*$")
_PROMPT = re.compile(r"(?:^|\n)\[confirm\] ([^\r\n]*?)  \(([^\r\n]*?)\)\. Run it\? \[y/N\]")
# Freefall keeps printing the next planned steps while a question is open; only these lines mean it gave up on it.
_MOVED_ON = re.compile(r"\]\s+(?:DENIED |result:|stopped:)")
_ENDED = re.compile(r"\]\s*result:")
_WIN_KEY = re.compile(r"press (?:win|cmd|super)", re.I)
_APP_NAME = r'type "([A-Za-z0-9][A-Za-z0-9 .+&-]{1,39})'
_ASK_ANYWAY = {"cmd", "command prompt", "powershell", "windows powershell", "terminal", "windows terminal", "wsl", "bash", "run",
               "regedit", "registry editor"}
_QUIET_VERBS = {"say", "done", "move", "wait", "note", "task", "inspect", "point", "focus", "release"}
_VERB_WORDS = {"double": "double-click"}


# ── command line ─────────────────────────────────────────────────────────────
def command() -> Optional[List[str]]:
    """The Freefall CLI to run: FREEFALL_EXE if set (may hold several words), else the pinned venv's exe."""
    override = os.getenv("FREEFALL_EXE", "").strip()
    if override:
        return [p.strip('"') for p in shlex.split(override, posix=False)]
    exe = HELPER_DIR / "venv" / ("Scripts/freefall.exe" if WIN else "bin/freefall")
    return [str(exe)] if exe.exists() else None


def provider_for(env: Mapping[str, str] = os.environ) -> Optional[str]:
    """Freefall's `vendor:model` for Zoha's current brain, or None if there is no safe guess."""
    explicit = (env.get("FREEFALL_PROVIDER") or "").strip()
    if explicit:
        return explicit
    brain = (env.get("LLM_PROVIDER") or "gemini").strip().lower()
    if brain == "gemini":
        return "gemini:" + ((env.get("GEMINI_MODEL") or "").strip() or "gemini-3.5-flash-lite")
    if brain == "local":
        return "ollama:" + ((env.get("LOCAL_LLM_MODEL") or "").strip() or "qwen3.5:4b")
    if brain == "openai" and "openrouter.ai" in (env.get("LLM_BASE_URL") or "https://openrouter.ai/api/v1"):
        model = (env.get("LLM_MODEL") or "").strip()
        return f"openrouter:{model}" if model else None
    return None


def build_argv(task: str, provider: str, live: bool = False) -> List[str]:
    argv = [*(command() or []), "run", "--text", task, "--provider", provider, "--decider", "local",
            *(["--live", "--yes-live"] if live else ["--dry-run"]), "--quiet", "--runs-dir", "runs"]
    if provider.startswith("openrouter:") and not os.getenv("OPENROUTER_API_KEY") and os.getenv("LLM_API_KEY"):
        argv += ["--key-env", "openrouter=LLM_API_KEY"]   # Zoha's key variable; the key itself never goes on the command line
    return argv


def _fresh_data_dir() -> Path:
    """Freefall keeps unfinished tasks and shows them to the model again on the next run, so an old request could be
    acted on later. Zoha gives it a data folder of its own and clears the task list before every run."""
    data = HELPER_DIR / "data"
    data.mkdir(parents=True, exist_ok=True)
    try:
        for f in data.glob("tasks.sqlite*"):
            f.unlink()
    except OSError:                       # still held by a dying process: use an empty folder instead
        return Path(tempfile.mkdtemp(prefix="run-", dir=data))
    return data


def _child_env() -> dict:
    """Call once per run, while holding _busy: it also clears the last run's task list."""
    return {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", "FREEFALL_DATA_DIR": str(_fresh_data_dir())}


def enabled(env: Mapping[str, str] = os.environ) -> bool:
    return (env.get("FREEFALL_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        if WIN:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW, timeout=10)
        else:
            proc.kill()
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.kill()
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        pass


# ── reading Freefall's output ────────────────────────────────────────────────
def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_REPLY else text[:MAX_REPLY - 1].rstrip() + "…"


def speakable(verb: str, args: str) -> Optional[str]:
    """`click 640 360` → `click`; `press #12 (button "Send")` → `press (button "Send")`; noise → None."""
    if verb in _QUIET_VERBS:
        return None
    head, quote, tail = args.partition('"')
    head = re.sub(r"(?:^|\s)#?-?\d+(?:\.\d+)?,?(?=\s|$)", " ", head)
    tail = re.sub(r'(?:\\n)+"', '" and press Enter', tail).replace("\\n", " ")     # a typed line break, said in words
    words = " ".join(f"{_VERB_WORDS.get(verb, verb)} {head}".split())
    return f"{words} {quote}{tail}".strip() if quote else words


def spoken_steps(output: str) -> List[str]:
    steps: List[str] = []
    for line in output.splitlines():
        m = _CMD.search(line)
        if m:
            s = speakable(m.group(1), m.group(2).strip())
            if s and (not steps or steps[-1] != s):
                steps.append(s)
    return steps


def _launch(cmds: List[str], i: int) -> Optional[str]:
    """The app name if step i starts an app from the Start menu (Win key, its name, Enter), else None."""
    before = [c for c in cmds[:i] if c.split(" ", 1)[0] not in ("wait", "say", "move", "note")]
    m = re.fullmatch(_APP_NAME + r'\\n"', cmds[i])
    if not m and cmds[i] in ("press return", "press enter") and before:
        m = re.fullmatch(_APP_NAME + '"', before.pop())
    if not m or not before or not _WIN_KEY.fullmatch(before[-1]):
        return None
    name = m.group(1).strip().lower()
    return None if name in _ASK_ANYWAY else name


def _commands(output: str) -> List[str]:
    return [f"{m.group(1)} {m.group(2).strip()}".strip() for m in _CMD.finditer(output.replace("\r", ""))]


def launches(output: str) -> Tuple[str, ...]:
    """Apps the plan starts from the Start menu. The user hears them in the plan, so its yes covers starting them."""
    cmds = _commands(output)
    return tuple(sorted({n for n in (_launch(cmds, i) for i in range(len(cmds))) if n}))


def _outcome(output: str) -> Tuple[Optional[str], str]:
    outcome, reason = None, ""
    for line in output.splitlines():
        r = _RESULT.search(line)
        if r:
            outcome, reason = r.group(1), (r.group(2) or r.group(3) or "").strip().rstrip(".")
    return outcome, reason


def _failure(code: int, output: str) -> Optional[str]:
    outcome, reason = _outcome(output)
    if code == 0 and outcome in (None, "done"):
        return None
    if not reason:
        tail = [ln.strip() for ln in output.splitlines() if ln.strip()]
        reason = tail[-1].rstrip(".") if tail else f"exit code {code}"
    return reason


def summarize(code: int, output: str) -> str:
    why = _failure(code, output)
    if why:
        return _clip(f"Error: Freefall stopped: {why}. Nothing was clicked.")
    steps, (_, reason) = spoken_steps(output), _outcome(output)
    plan = f"Freefall planned {len(steps)} step{'s' if len(steps) != 1 else ''}"
    if steps:
        plan += ": " + ", ".join(steps[:5]) + (", …" if len(steps) > 5 else "")
    said = f". It said: {reason}" if reason else ""
    return _clip(f"Dry run, nothing was clicked. {plan}{said}")


# ── dry run ──────────────────────────────────────────────────────────────────
@dataclass
class DryResult:
    ok: bool
    text: str                       # one spoken-length sentence
    steps: List[str] = field(default_factory=list)
    launches: Tuple[str, ...] = ()


def _run_process(argv: List[str], timeout: float) -> Tuple[Optional[int], str]:
    """Run Freefall in its helper folder. Returns (exit code or None on timeout, decoded output)."""
    HELPER_DIR.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(argv, cwd=str(HELPER_DIR), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, env=_child_env(), creationflags=NO_WINDOW)
    try:
        raw, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        return None, ""
    return proc.returncode, raw.decode("utf-8", errors="replace")


def dry_run(task: str, provider: str, timeout: float) -> DryResult:
    """Ask Freefall to plan `task` on the screen without touching anything."""
    if command() is None:
        return DryResult(False, f"Error: the Freefall screen agent isn't installed yet. Run: {INSTALL_HINT}")
    if not _busy.acquire(blocking=False):
        return DryResult(False, BUSY)
    _show("think", label="Planning")
    try:
        try:
            code, output = _run_process(build_argv(task, provider), timeout)
        except OSError as e:
            return DryResult(False, _clip(f"Error: couldn't start Freefall ({e.strerror or type(e).__name__}). Try: {INSTALL_HINT}"))
        if code is None:
            return DryResult(False, f"Error: I gave up on that screen task after {int(timeout)} seconds and stopped Freefall. Nothing was clicked.")
        text = summarize(code, output)
        return DryResult(not text.startswith("Error:"), text, spoken_steps(output), launches(output))
    finally:
        _busy.release()
        _show("stop")


def run_task(task: str, provider: str, timeout: float) -> str:
    """Dry run only. Always returns one short sentence."""
    return dry_run(task, provider, timeout).text


# ── live run ─────────────────────────────────────────────────────────────────
def _show(kind: str, **data) -> None:
    """Tell the on-screen orb what is happening. Never lets a drawing problem touch the job."""
    from . import tools as T

    try:
        T.CTX.screen(kind, **data)
    except Exception:  # noqa: BLE001
        log.exception("orb event failed")


def plan_first(env: Mapping[str, str] = os.environ) -> bool:
    """FREEFALL_PLAN_FIRST=false: a task the user asks for with "on my screen, …" starts without reading the plan out."""
    return (env.get("FREEFALL_PLAN_FIRST") or "true").strip().lower() not in ("0", "false", "no", "off")


def _announce(text: str) -> None:
    from . import tools as T

    try:
        T.CTX.announce(text)
    except Exception:  # noqa: BLE001 - speaking must never kill the job
        pass


class LiveJob:
    """One live Freefall run in the background. Its questions go through zoha.confirm, one at a time."""

    def __init__(self, task: str, provider: str, timeout: float, launches: Tuple[str, ...] = ()):
        self.task, self.provider, self.timeout, self.launches = task, provider, timeout, launches
        self.proc: Optional[subprocess.Popen] = None
        self.output = ""
        self.stopped = self.timed_out = False
        self.done = threading.Event()
        self._lock = threading.Lock()
        self._steps = StepTracker(_show)
        self._prompt: Optional[int] = None      # id of the open Freefall question, if any
        self._prompt_since = 0.0
        self._prompt_ids = 0
        self._scan = 0                          # how far self.output has been searched for questions
        self._held = None                       # the action we gave zoha.confirm for the open question
        self._paused = 0.0                      # time spent waiting for the user's answers (not counted in the timeout)

    def start(self) -> None:
        HELPER_DIR.mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(build_argv(self.task, self.provider, live=True), cwd=str(HELPER_DIR), stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=_child_env(), creationflags=NO_WINDOW)
        self._t0 = time.time()
        _show("think", label="Starting")
        threading.Thread(target=self._read, name="freefall-read", daemon=True).start()
        threading.Thread(target=self._watch, name="freefall-watch", daemon=True).start()

    # output → questions
    def _read(self) -> None:
        dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while True:
            chunk = self.proc.stdout.read1(4096) if self.proc and self.proc.stdout else b""
            if not chunk:
                break
            text = dec.decode(chunk)
            with self._lock:
                self.output += text
                if self._prompt is not None and _MOVED_ON.search(self.output, self._scan):
                    self._close_prompt()                      # Freefall refused the step itself: withdraw the question
                ended = _ENDED.search(self.output, self._scan)
            try:
                self._steps.feed(text)
            except Exception:  # noqa: BLE001 - the orb is decoration; the questions below are not
                log.exception("orb step failed")
            while m := _PROMPT.search(self.output, self._scan):
                self._scan = m.end()
                self._ask(m.group(1).strip(), m.group(2).strip())
            if ended:
                try:
                    self.proc.stdin.close()                   # an unanswered question would keep Freefall from exiting
                except Exception:  # noqa: BLE001
                    pass

    def _ask(self, describe: str, reason: str) -> None:
        from . import confirm

        with self._lock:
            self._prompt_ids += 1
            pid = self._prompt_ids
            self._prompt, self._prompt_since = pid, time.time()
            cmds = _commands(self.output)
            at = max((i for i, c in enumerate(cmds) if c == describe), default=None)
            app = _launch(cmds, at) if at is not None else None
            step = speakable(*(describe.split(" ", 1) + [""])[:2]) or describe
            question = _clip(f"Before I {step} on your screen: {reason}.")
            self._held = lambda: self._answer(pid, True)
        if app and (app in self.launches or re.search(rf"(?<!\w){re.escape(app)}(?!\w)", self.task, re.I)):
            log.info("Freefall asks: %s (%s) - the user asked for %s or agreed to it in the plan", describe, reason, app)
            self._answer(pid, True)
            return
        log.info("Freefall asks: %s (%s)", describe, reason)
        _show("ask", label="Waiting for your yes")
        confirm.request("screen_step", question, self._held, on_cancel=lambda: self._answer(pid, False), window=PROMPT_WINDOW)
        _announce(f"{question} Should I go ahead?")

    def _close_prompt(self) -> None:
        """Caller holds self._lock. Forget the open question and take it back from zoha.confirm if it's still ours."""
        from . import confirm

        log.info("Freefall gave up on its question")
        self._paused += time.time() - self._prompt_since
        self._prompt = None
        held, self._held = self._held, None
        p = confirm.pending()
        if held is not None and p and p.get("action") is held:
            threading.Thread(target=confirm.cancel, daemon=True).start()   # its on_cancel finds no open question: no-op

    def _answer(self, pid: int, yes: bool) -> str:
        with self._lock:
            if self._prompt != pid or self.done.is_set():
                return "That question had already timed out, so the screen agent skipped that step."
            self._paused += time.time() - self._prompt_since
            self._prompt, self._held = None, None
            try:
                self.proc.stdin.write(b"y\n" if yes else b"n\n")
                self.proc.stdin.flush()
                log.info("Answered Freefall: %s", "yes" if yes else "no")
            except Exception:  # noqa: BLE001
                return "Error: the screen agent had already stopped."
        self._steps.current()
        return "Okay, going ahead." if yes else "Okay, I'll skip that step."

    def _expire(self) -> None:
        """No answer in time: say "no" for the user, so Freefall never sits on a stuck question."""
        from . import confirm

        with self._lock:
            if self._prompt is None or time.time() - self._prompt_since < PROMPT_WINDOW:
                return
            pid, held = self._prompt, self._held
        self._answer(pid, False)
        p = confirm.pending()
        if p and p.get("action") is held:
            confirm.cancel()

    # timeout, stop, result
    def _watch(self) -> None:
        while self.proc.poll() is None:
            self._expire()
            with self._lock:
                waiting = time.time() - self._prompt_since if self._prompt is not None else 0.0
                over = time.time() - self._t0 - self._paused - waiting > self.timeout
            if self.stopped or over:
                self.timed_out = over and not self.stopped
                _kill_tree(self.proc)
                break
            time.sleep(0.1)
        try:
            self.proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.2)                                       # let the reader take the last lines
        with self._lock:
            if self._prompt is not None:
                self._close_prompt()
        msg = None if self.stopped else self.result()
        log.info("Screen task ended: %s", msg or "stopped by the user")
        good = bool(msg) and msg.startswith("Done")
        _show("done" if good else "stop" if self.stopped else "error", label="Done" if good else "Stopped")
        self.done.set()
        _finish(self)
        if msg:
            _announce(msg)

    def result(self) -> str:
        if self.timed_out:
            return f"I stopped the screen task after {int(self.timeout)} seconds because it was taking too long."
        why = _failure(self.proc.returncode if self.proc else 1, self.output)
        if why:
            return _clip(f"The screen task stopped: {why}.")
        _, reason = _outcome(self.output)
        return _clip(f"Done on your screen: {reason}." if reason else "Done on your screen.")

    def stop(self, wait: float = 6.0) -> None:
        self.stopped = True
        self.done.wait(wait)


def _finish(job: LiveJob) -> None:
    global _job
    if _job is job:
        _job = None
        _busy.release()


def job_running() -> bool:
    return _job is not None and not _job.done.is_set()


def start_live(task: str, provider: str, timeout: float, launches: Tuple[str, ...] = ()) -> str:
    """Start the live run in the background (only the ask-first gate calls this, after the user's yes)."""
    global _job
    if command() is None:
        return f"Error: the Freefall screen agent isn't installed yet. Run: {INSTALL_HINT}"
    if not _busy.acquire(blocking=False):
        return BUSY
    job = LiveJob(task, provider, timeout, launches)
    try:
        job.start()
    except OSError as e:
        _busy.release()
        return _clip(f"Error: couldn't start Freefall ({e.strerror or type(e).__name__}). Try: {INSTALL_HINT}")
    _job = job
    return "Okay, starting. Please leave the mouse and keyboard alone, it can take a few seconds. Say 'Zoha, stop' to stop me."


def stop_job() -> Optional[str]:
    """Stop the live run, if one is going. Returns what to say, or None when nothing was running."""
    job = _job
    if job is None or job.done.is_set():
        return None
    job.stop()
    return "Okay, I stopped the screen task."
