# Play and resume Snake in Rex

The prepared demo runs in a private Archil sandbox. The Node server uses a single save file on the mounted Archil Disk. Every accepted move saves the new board. Save progress pauses the game and confirms the current state. A browser reopens the board without browser storage.

For a different sandbox on the same Disk, [watch and verify three recorded replacements](recovery/README.md). The standalone verifier below restarts the same sandbox.

## Prepare and verify a demo library

Run from the repository root with Node 24. Install the tools without adding dependencies to the desktop project.

```sh
npm install --prefix .snake-tools --no-audit --no-fund disk@1.19.1 playwright@1.65.2
export SNAKE_ARCHIL_MODULES="$PWD/.snake-tools/node_modules"
export SNAKE_PLAYWRIGHT_MODULE="$SNAKE_ARCHIL_MODULES/playwright/index.mjs"
```

Use a private environment for `ARCHIL_API_KEY`, `ARCHIL_REGION` and `ARCHIL_DISK_ID`. Set `SIDEWORK_DATA_DIR` to an isolated absolute library path and `SNAKE_PROJECT_ROOT` to the absolute folder that owns your existing Codex chat. Run `node snake/archil.mjs verify` with Chrome installed. The check plays two moves, saves at score 1, compares the saved bytes on Disk, stops and restarts the same sandbox, opens a fresh browser context, compares the entire game and then makes a third move. The runner stops the sandbox and keeps the save. Set `SNAKE_VERIFY_ROUNDS=3` to repeat the browser play, stop, restore, and continuation checks on three boards within the same sandbox. Use a separate library for verification runs that replace the board.

## Open the saved game from Rex

Start SideWork in Rex with the same `SIDEWORK_DATA_DIR`. To let Rex restart the preview, set `SNAKE_PREVIEW_LAUNCHER` to the absolute path of an executable wrapper that sets the private environment above and passes its arguments to `node snake/archil.mjs`. The launcher receives `play` and opens a private Mac loopback tunnel for up to five minutes. When the session ends, the sandbox stops and the save remains on Disk.

- Choose **Snake game** and press Enter.
- Press `p` to start the private preview and open it. Resume with the arrow keys or direction buttons. **Save progress** pauses and saves, and **New game** replaces the current board.
- Press `l` in the Rex card for the launch, save, stop, restart, restore and continued-play events.
- Press `g` to choose a Codex chat from the project folder. After selecting it, press `g` to open it alongside SideWork.

The launch settings, sandbox reference, and run trace live in the local SideWork library. Keep that directory out of Git. The demo uses one shared game and one prepared project. General import and phone access have separate acceptance checks.
