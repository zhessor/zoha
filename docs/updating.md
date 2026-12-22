# Updating Zoha

Your settings (`.env`), everything in `data/` (memory, notes, browser sign-ins) and your own files in `plugins/` stay as they are.

## The quick way

Close Zoha first: right-click her tray icon and choose Quit. Closing the window only hides her.

**From version 0.2.0 on:**

```powershell
cd zoha
powershell -ExecutionPolicy Bypass -File update.ps1
```

**From version 0.1.0**, get the updater once, then run it:

```powershell
cd zoha
git pull
powershell -ExecutionPolicy Bypass -File update.ps1
```

The updater gets the new code, installs new packages and offers the optional extras. New settings are added to the end of your `.env`,
switched off, and a backup of the old file goes to `data/`. If you changed one of Zoha's own files, it stops before touching anything.

To see your version: `python -c "import zoha; print(zoha.__version__)"`. Version 0.1.0 says "2.0.0" by mistake.

## If you downloaded the ZIP

1. Download the new ZIP from [GitHub](https://github.com/zhessor/zoha) (Code > Download ZIP) and unpack it to a **new** folder.
2. Copy `.env`, the `data` folder and any plugins you wrote from the old folder to the new one.
3. In the new folder run `powershell -ExecutionPolicy Bypass -File setup.ps1`. It keeps your `.env`.
4. Start Zoha from the new folder. When everything works, delete the old one.

Using `git clone` instead of the ZIP makes later updates one command.

## By hand

```powershell
git pull
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m pip install -r requirements-extras.txt   # optional
.\venv\Scripts\python.exe scripts\update_env.py                        # lists new settings
```

Without a `venv` folder, use `python` (or `py`) in place of `.\venv\Scripts\python.exe`.

## What changes from 0.1.0 to 0.2.0

Nothing you use today needs a new setting.

| New | On by default | To use it |
|---|---|---|
| Data card | Yes | `DATA_CARD=false` turns it off |
| Cursor in Zoha's browser | Yes | `BROWSER_CURSOR=false` turns it off |
| Every website in Zoha's browser | No | `USE_OWN_BROWSER=true` |
| Ignores what your speakers play | Once the extras are installed | `requirements-extras.txt` (Windows) |
| MCP tools | No | The extras, then `mcp_servers.json` ([how](plugins.md#tools-from-mcp-servers)) |
| Screen tasks | No | `scripts\install_freefall.ps1`, then `FREEFALL_ENABLED=true` ([how](plugins.md#screen-tasks-screen_taskpy)) |

If your `.env` says `GEMINI_MODEL=gemini-2.5-flash` and Zoha stops answering, change it to `gemini-3.5-flash-lite`. Google no longer offers
the old model to new users.

## If something goes wrong

- **"You changed these files":** run `git stash`, update, then `git stash pop` to put your changes back.
- **A package didn't install:** Zoha is probably still open. Quit her from the tray and run the updater again.
- **You want the old version back:** `git checkout 8ea8ea2` is 0.1.0. `git checkout main` returns to the newest.
- Still stuck? [Open an issue](https://github.com/zhessor/zoha/issues) with the message you got. Leave out your keys.
