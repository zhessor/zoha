"""Stand-in for the Freefall CLI in tests.

FAKE_FREEFALL_MODE = ok | fail | hang | cp1252 | confirm | confirm2 | moveon | stream | launch
  confirm / confirm2: ask one / two "[confirm] ... Run it? [y/N] " questions and read each answer from stdin
  moveon:             ask, get no answer, refuse after a short wait and move on (Freefall's own 60 s timeout, shortened)
  stream:             like the real one, print the next planned steps while the question is still open
  launch:             start Notepad from the Start menu; Freefall asks before Enter
"""
import os
import sys
import time

mode = os.environ.get("FAKE_FREEFALL_MODE", "ok")
out = sys.stdout.buffer


def say(line: bytes, newline: bool = True) -> None:
    out.write(line + (b"\n" if newline else b""))
    out.flush()


say(("ARGV: " + " ".join(sys.argv[1:])).encode())
say(f"CWD: {os.getcwd()}".encode())

if mode == "hang":
    time.sleep(60)
elif mode == "fail":
    say(b"[  0.223] provider error: no Gemini API key (set GEMINI_API_KEY)")
    say(b"[  0.225] result: error after 1 turn(s), 0 command(s) [no Gemini API key (set GEMINI_API_KEY)]")
    sys.exit(1)
elif mode in ("confirm", "confirm2", "moveon"):
    say(b"[  0.278] cmd 1.1  click 640 360")
    answers = []
    for _ in range(2 if mode == "confirm2" else 1):
        say(b"\n[confirm] press ctrl+w  (closing a window (unsaved)). Run it? [y/N] ", newline=False)
        if mode == "moveon":
            time.sleep(1.5)
            say(b"[  2.000]   DENIED press ctrl+w: closing a window (unsaved) (not confirmed)")
            time.sleep(1.5)
            answers.append("timeout")
            break
        answers.append(sys.stdin.readline().strip())
        say(f"ANSWER: {answers[-1]}".encode())
    did = "closed the window" if answers and all(a == "y" for a in answers) else "left the window open"
    say(f"[  3.000] result: done after 1 turn(s), 2 command(s): {did}".encode())
    say(f"STDIN-ANSWERS: {answers}".encode())
elif mode in ("stream", "launch"):
    say(b"[ 18.224] cmd 3.1  press win")
    say(b'[ 19.111] cmd 3.3  type "notepad\\n"')
    # the next steps arrive glued to the prompt line, exactly as in the 22 Dec run
    say(b'\n[confirm] type "notepad\\n"  (the focused element is unknown). Run it? [y/N] ', newline=False)
    time.sleep(0.4)
    say(b"[ 19.900] cmd 3.4  wait 500")
    say(b'[ 19.901] cmd 3.5  type "hello"')
    answer = sys.stdin.readline().strip()
    if answer == "y":
        say(b"[ 25.000] result: done after 3 turn(s), 6 command(s): Opened Notepad and typed hello")
    else:
        say(b'[ 25.000]   DENIED type "notepad\\n": the focused element is unknown (not confirmed)')
        say(b"[ 25.001] result: stopped after 3 turn(s), 6 command(s) [type denied]")
        sys.stdin.read()          # Freefall's stuck input thread: it only exits once its input is closed
else:
    if mode == "cp1252":
        say(b"[  0.100] note: \x93smart quotes\x94 from a cp1252 console")
    say(b'[  0.278] cmd 1.1  say "This is a dry run."')
    say(b"[  0.278] cmd 1.2  move 640 360")
    say(b"[  0.278] cmd 1.3  click 640 360")
    say(b'[  0.278] cmd 1.4  type "hello from Freefall"')
    say(b'[  0.278] cmd 1.5  done "dry run finished"')
    say(b"[  0.321] result: done after 1 turn(s), 5 command(s): dry run finished, nothing was sent to your apps")
    say(b"log: runs\\20261221-011503-783e30.jsonl")
