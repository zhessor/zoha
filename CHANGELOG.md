# Changelog

All notable changes to Zoha. Versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2026-12-22
To update from 0.1.0: quit Zoha, then `git pull` and `powershell -ExecutionPolicy Bypass -File update.ps1`. Details: [docs/updating.md](docs/updating.md).

- **Screen tasks**, built on [Freefall](https://github.com/walidboulanouar/freefall) (MIT): "on my screen, open Notepad and type hello".
  Off by default. Zoha asks before any picture of your screen is sent to the AI model, reads the plan out, acts only after a yes and
  asks again before every risky step. "Zoha, stop" ends it; "stop sharing my screen" withdraws permission.
- An on-screen orb shows where Zoha is working during a screen task. Hidden from screenshots unless `SCREEN_ORB_IN_RECORDINGS=true`.
- `FREEFALL_PLAN_FIRST=false` starts your own "on my screen" tasks without reading the plan out first.
- **Zoha's cursor**: in her own browser you see her move, click and type. `BROWSER_CURSOR=false` hides it.
- `USE_OWN_BROWSER=true` opens every website in the browser she can operate.
- **Data card**: weather, PC stats, news, timers, files and more slide in as a small window while Zoha talks. `DATA_CARD=false` turns it off.
- **Echo guard** (optional, experimental; tested in simulation so far): keeps music, videos and Zoha's own voice from being mistaken for you. Built on
  SpeexDSP and WebRTC; `pip install -r requirements-extras.txt`, `ECHO_GUARD=false` turns it off.
- **MCP tools** (optional): use ready-made tool servers by listing them in `mcp_servers.json`. Read-only tools run directly; anything else needs your yes.
- Default Gemini model is now `gemini-3.5-flash-lite` (Google retired `gemini-2.5-flash`).
- `update.ps1` updates Zoha in one step and keeps your settings, data and plugins.
- She refuses to type into a window that shows a private file such as `.env` or a key.
- Fixed: two sentences in one breath ("open Spotify. Set volume to 40") are two commands.
- Fixed: "open YouTube and search for ..." searches on YouTube, also when you search for "Zoha".
- Fixed: weather without a home city asks which city instead of failing.
- Fixed: the version number (0.1.0 called itself 2.0.0).
- Fixed: questions Zoha speaks herself were cut off at the first apostrophe.

## [0.1.0] - 2026-11-28
First public release.

- Voice-first desktop assistant for Windows (wake word, speech in and out, text mode).
- Always asks before acting: shutdown, restart, sleep and website changes need a clear yes.
- Builds checked web pages (starter templates, 3D theme, lint and auto-fix).
- Bring your own brain: Gemini, any OpenAI-compatible API, or any local Ollama model.
- Plugins folder and an optional website/CMS plugin.
- Skills are plain Markdown files with a name/description header; `python -m zoha.skill_install install <url>` adds one.
- Publish a page online with a yes (`site_publish`, Netlify), learnable routines, a business desk plugin (quotations, unpaid invoices, follow-up drafts) and an embeddable chat widget server.
- 92+ automated tests and GitHub Actions CI (Windows and Ubuntu).
- 30-second demo video (`docs/demo/`) and a docs site (MkDocs, published by GitHub Actions).
- Apache-2.0 licence.
