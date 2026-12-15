# Open your own app in Rex

Projects can launch a trusted app in a private Archil sandbox. Each local project folder has a separate save directory on a mounted Disk. SideWork snapshots the files you list when you register the folder. Register the folder again to pick up edits. Stop an active preview before reopening the new version. Existing saves stay with the registered project.

## Prepare the app

Put a `sidework-app.json` in the project folder. For a Node server:

```json
{
  "name": "My maze",
  "image": "node:24-bookworm",
  "command": "node server.mjs",
  "port": 3000,
  "files": ["server.mjs", "index.html"],
  "saveEnv": "SIDEWORK_SAVE_DIR",
  "saveFile": "game.json"
}
```

List the actual source and assets. The command runs remotely in the selected image. Choose a trusted image and command, include everything the command needs and bind the server to `HOST` and `PORT`. The private preview waits for an HTTP response at the root path. The application receives the mounted directory in the environment variable named by `saveEnv`. Set `saveFile` to a relative file in that directory to see save changes and restart verification in the trace.

The app owns serialization, atomic saves, the visible save confirmation and its behavior after reopening. For a game, persist all state needed for the next move and reopen paused. Keep the previous confirmed save if writing the next one fails. SideWork observes file hashes independently of app-specific fields. The included [Snake app](../snake/sidework-app.json) uses the same manifest format.

## Open Projects

Install Node 24, then install the locked dependencies from the SideWork repository root:

```sh
npm ci --prefix apps
npm ci --prefix desktop
```

Set `ARCHIL_REGION` and `ARCHIL_DISK_ID` to your existing regional Disk and set `SIDEWORK_ARCHIL_KEY_FILE` to the local file holding your regional API key, or supply `ARCHIL_API_KEY` to the launcher environment. Start `npm --prefix desktop start` in Rex. The controller runs on the awake Mac, with a private loopback connection to the sandbox. The preview is bounded to five minutes and the runtime requests a stop at the end.

1. In **Projects**, press **a** for **Add app**, paste the prepared folder path, and press **Enter** to trust and register it.
2. Select its card and press **Enter** to open the app. The private preview gets keyboard focus.
3. Return to the card in Rex and use **s** to stop the sandbox. Wait for the stopped state.
4. Reopen Rex using the same SideWork data directory. Select the card and press **Enter** to resume the saved app.
5. Use **l** on the card to read the lifecycle and save trace. Use **g** to choose or open the project's existing Codex chat.

If Projects says **App changed**, review the updated registration and open it again. Stop an older preview before opening the new version. The controller accepts `open <root> [expectedVersion]` so Projects can pass the version it displayed. A stale selection fails before contacting Archil. Callers that omit the version retain the original behavior. `stop <root>` stays available for recovery.

The preview URL is local to the Mac. Run the owner walkthrough in a fresh browser session to verify that the app retrieves its state from the Disk. Loading a prepared app trusts it to read and write its own mounted save directory.

## Check recovery

A normal resume restarts the registered sandbox when it is still available. If the sandbox is gone, Open can create a new one and check the same save before starting the app. SideWork never deletes a user's sandbox during this flow. [Inspect three recorded replacements and verify them offline](../snake/recovery/README.md).

Keep one writer per save. If Stop is unconfirmed or the final Disk read fails, retry **Stop app** from the original library. A separate copy of a library cannot release an in-flight writer. If a mismatch persists, keep the verified save and investigate before making more changes. A save check compares bytes. Check the application's own display in a clean browser to confirm where play actually resumes.

If a reservation is incomplete, the sandbox may already be stopped. A second launcher might still be creating its marker. Leave the directory alone. Ask the Disk operator to reconcile the specific app registration and confirm that no preview or launch is pending before resolving an abandoned marker. Then retry **Stop app** in the original library. For an older preview without a reservation, verify the exact sandbox in Archil and stop it there. Opening an already stopped older game still works.
