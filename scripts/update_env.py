"""
Shows an existing .env the settings that newer versions of Zoha added.

New settings are appended as comments, so nothing changes until you remove the '#'. Your own lines are never touched, a
backup goes to data/, and values are never printed (they can be keys).
"""

from __future__ import annotations

import datetime as dt
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RETIRED = {"GEMINI_MODEL": {"gemini-2.5-flash": "gemini-3.5-flash-lite"}}


def missing(env: str, example: str) -> list:
    """Lines from the example whose setting isn't in .env, neither set nor commented."""
    have = set(re.findall(r"(?m)^\s*#?\s*([A-Z][A-Z0-9_]+)\s*=", env))
    return [ln.strip() for ln in example.splitlines()
            if (m := re.match(r"([A-Z][A-Z0-9_]+)\s*=", ln)) and m.group(1) not in have]


def retired(env: str) -> list:
    out = []
    for key, models in RETIRED.items():
        m = re.search(rf"(?m)^\s*{key}\s*=\s*([^\s#]+)", env)
        if m and m.group(1).strip("\"'") in models:
            old = m.group(1).strip("\"'")
            out.append(f"{key} is {old}, which Google no longer offers to new users. If she stops answering, change it to {models[old]}.")
    return out


def update(root: pathlib.Path = ROOT) -> list:
    path = root / ".env"
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    new = missing(text, (root / ".env.example").read_text(encoding="utf-8"))
    if new:
        (root / "data").mkdir(exist_ok=True)
        (root / "data" / f"env-backup-{dt.datetime.now():%Y%m%d-%H%M%S}.txt").write_bytes(raw)
        nl = "\r\n" if "\r\n" in text else "\n"
        block = ["", f"# New settings, added {dt.date.today()}. Remove the '#' to use one; .env.example explains them.", *("# " + ln for ln in new), ""]
        with path.open("ab") as f:
            f.write(((nl if text and not text.endswith("\n") else "") + nl.join(block)).encode("utf-8"))
    return [ln.split("=", 1)[0].strip() for ln in new]


if __name__ == "__main__":
    names = update()
    print(f"New settings you can use (added to .env, switched off): {', '.join(names)}" if names else "Your .env already has every setting.")
    for note in retired((ROOT / ".env").read_text(encoding="utf-8-sig")):
        print("Note:", note)
    sys.exit(0)
