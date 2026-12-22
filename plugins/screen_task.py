"""
Screen tasks: Zoha hands "do this in another app on my screen" to the Freefall screen agent.

    "Zoha, on my screen, open Notepad and type hello"      "in Excel, sort column B by date"

Freefall (https://github.com/walidboulanouar/freefall, MIT) is a separate, pinned helper; install it with
    powershell -ExecutionPolicy Bypass -File scripts\\install_freefall.ps1

How it stays safe:
0. The first time, Zoha says who would receive pictures of your screen and waits for your yes (zoha/screen_consent.py).
   "Zoha, stop sharing my screen" takes it back.
1. Freefall first makes a DRY RUN (it looks at the screen and plans, touching nothing).
2. Zoha reads the plan out and asks "Should I go ahead?". Only a clear yes as your very next answer starts it.
3. While it works, every risky step Freefall flags (sending, deleting, paying, passwords, closing apps) is
   another spoken yes/no. (Starting an app you already heard in the plan doesn't ask twice.) Anything but a clear yes means no. "Zoha, stop" or Esc twice stops it at once.

It is OFF until you set FREEFALL_ENABLED=true in .env, because Freefall sends screenshots to the AI model it
uses. FREEFALL_PLAN_FIRST=false skips step 2 for tasks you ask for yourself with "on my screen, …" (steps 0 and 3 stay).
FREEFALL_PROVIDER picks that model (vendor:model, e.g. gemini:gemini-3.5-flash-lite); empty = the same model
as Zoha's brain. FREEFALL_TIMEOUT is in seconds (default 180; time spent waiting for your answers doesn't count).
"""

import os

from zoha import confirm
from zoha import freefall_bridge as F
from zoha import screen_consent
from zoha.tools import CTX, tool

DEFAULT_TIMEOUT = 180.0


def _timeout() -> float:
    try:
        return max(10.0, min(900.0, float(os.getenv("FREEFALL_TIMEOUT", "") or DEFAULT_TIMEOUT)))
    except ValueError:
        return DEFAULT_TIMEOUT


@tool("screen_task", "Do something in another desktop app on the user's screen (not Zoha's own browser), e.g. 'in Excel, sort "
      "column B'. Pass the user's request as one plain instruction. It plans first and the user confirms before anything is clicked.",
      "Working on your screen", "🖥️",
      task=("string", "The instruction, in plain words", True))
def screen_task(task: str) -> str:
    task = (task or "").strip()
    if not task:
        return "What should I do on your screen?"
    if not F.enabled(os.environ):
        return ("Screen tasks are switched off. They send screenshots to your AI model, so turn them on only if "
                "you're happy with that: set FREEFALL_ENABLED=true in .env and restart me.")
    provider = F.provider_for(os.environ)
    if not provider:
        return "I don't know which model the screen agent should use. Set FREEFALL_PROVIDER in .env, e.g. gemini:gemini-3.5-flash-lite."
    asked, CTX.screen_request = CTX.screen_request, None
    # Skipping the plan is only for the user's own "on my screen, …"; a task the AI thought of is always read out first.
    run = _start if asked == task and not F.plan_first(os.environ) else _plan
    if not screen_consent.given(provider):
        def agreed() -> str:
            screen_consent.give(provider)
            return run(task, provider)                # with the plan step on, that is a new question with its own yes

        return confirm.request("screen_consent", screen_consent.question(provider), agreed)
    return run(task, provider)


def _start(task: str, provider: str) -> str:
    return F.start_live(task, provider, _timeout())


def _plan(task: str, provider: str) -> str:
    """Dry run, then hold the live run until the user's yes."""
    timeout = _timeout()
    plan = F.dry_run(task, provider, timeout)
    if not plan.ok:
        return plan.text
    if not plan.steps:
        return "The screen agent looked at your screen and found nothing to do for that. " + plan.text
    steps = ", then ".join(plan.steps[:5]) + (", and a few more steps" if len(plan.steps) > 5 else "")
    summary = F._clip(f"On your screen I'd {steps}. I'll ask again before anything risky.")

    def go() -> str:
        if not screen_consent.given(provider):
            return "You've stopped sharing your screen, so I didn't start."
        return F.start_live(task, provider, timeout, plan.launches)

    return confirm.request("screen_task", summary, go)


@tool("screen_sharing_off", "Withdraw permission to send pictures of the user's screen to the AI model: 'stop sharing my screen', "
      "'don't look at my screen any more'.", "Screen sharing off", "🙈")
def screen_sharing_off() -> str:
    return screen_consent.withdraw()
