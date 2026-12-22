# Zoha plugins

Every `.py` file in this folder is loaded when Zoha starts. Use it to give Zoha new tools
without touching the core code.

```python
from zoha.tools import tool

@tool("tool_name", "When the model should use it (one clear sentence).", "Label shown in the app", "⚡",
      city=("string", "What this argument is", True))   # (type, description, required[, enum])
def tool_name(city: str) -> str:
    return "Short plain-text result for the model to summarise"
```

Rules for good plugins:
- **One job per tool**, with a description that says *when* to use it.
- **Return short text.** The model reads it and answers in its own words.
- **Never log or return secrets.** Read keys from `.env` with `os.getenv`.
- **Ask before anything that can't be undone** (sending, paying, deleting). Return a summary
  and let the user confirm, the way `zoha/site_plugin.py` does.
- Files starting with `_` are ignored, which is handy for drafts.

See `coin_and_dice.py` for a working example. Pull requests that add plugins are welcome.

## Tools from MCP servers

[MCP](https://modelcontextprotocol.io) is the open standard for assistant tools. To give Zoha a ready-made server's tools:

```powershell
pip install -r requirements-extras.txt
copy mcp_servers.example.json mcp_servers.json
```

Edit `mcp_servers.json` (servers that start with `npx` need Node.js) and restart Zoha. Ask "which extra tools are connected?" to check.

- `"tools": [...]` picks the tools you need. Zoha loads at most 40, because all of them go to the AI with every message.
- Tools the server marks as read-only run directly. For the rest Zoha says what she'll do and waits for your yes.
  `"ask": "always"` asks for every tool; `"allow": ["tool_name"]` lets one you trust run without asking.
- Servers don't get Zoha's keys. Pass what one needs with `"env": {"TOKEN": "${MY_TOKEN}"}`, where `MY_TOKEN` is in `.env`.
- A server is a program with access to your PC. Add only ones you trust; their messages are in `data/mcp.log`.

## Screen tasks (`screen_task.py`)

Lets Zoha work in other desktop apps on your screen: "Zoha, on my screen, open Notepad and type hello". It hands
the request to [Freefall](https://github.com/walidboulanouar/freefall) (MIT), a separate screen agent that Zoha
installs as a pinned helper instead of copying its code:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_freefall.ps1   # installs the version pinned in helpers\freefall.lock.json
```

It is **off by default**, because Freefall sends screenshots to the AI model it uses. Set `FREEFALL_ENABLED=true` in
`.env` to turn it on. The first time, Zoha says who would receive pictures of your screen and waits for your **yes**; she
remembers it until you say "stop sharing my screen". Models that run on this PC need no permission. Freefall then makes a **dry run** and Zoha reads the plan out; nothing on the screen changes
until you say **yes**. While it works, every risky step Freefall flags (sending, deleting, paying, passwords, closing
apps) is another spoken yes/no, and anything but a clear yes means no. Say "Zoha, stop" or press Esc twice to stop it.
`FREEFALL_PROVIDER` picks the model (`vendor:model`, e.g. `gemini:gemini-3.5-flash-lite`, using the same `GEMINI_API_KEY` as Zoha; empty = Zoha's own model) and `FREEFALL_TIMEOUT` limits how
long a task can take.

While she works, a small teal orb shows where she is and what she's doing; it turns coral when she needs your yes. Clicks go through
it. It is hidden from screenshots, so it can't confuse the AI model. To film it, set `SCREEN_ORB_IN_RECORDINGS=true`; to turn it off,
`SCREEN_ORB=false`. `FREEFALL_PLAN_FIRST=false` skips the plan question for tasks you ask for yourself with "on my screen, …".
