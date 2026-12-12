# SideWork

Come back to a project in Rex and see what survived after its compute stopped. In **Projects**, inspect a saved game or check two workers’ answers against the same records. In **Explore**, read while other work runs.

## Try SideWork without an account

Use a Mac with macOS 15 or later, [Rex](https://www.superlogical.com/rex/docs/installation), Git, [Node.js 24](https://nodejs.org/en/download) with npm and Python 3. Open a local Rex pane. This draft lives on `codex/rex-first-minute` and requires repository access while private. Use a fresh directory for the clone.

```sh
git clone --branch codex/rex-first-minute --single-branch https://github.com/tpremrud/sidework.git
cd sidework
npm ci --prefix desktop
export SIDEWORK_DATA_DIR="$(mktemp -d)"
test -d "$SIDEWORK_DATA_DIR" && env -u ARCHIL_API_KEY -u ARCHIL_REGION \
  -u ARCHIL_DISK_ID -u SIDEWORK_ARCHIL_KEY_FILE npm --prefix desktop start
```

For the full comparison, use at least 34 columns and 18 rows. Wait for **Enter View restore result** on the selected Snake row in a new library. If you already have work here, select **Snake · Score 1 restored** under **Recorded on Archil**.

| In Rex | Press | What to look for |
| --- | --- | --- |
| Projects | **Enter** | Compare move 2 before and after the sandbox restart. The verifier reported a board and score match, then play reached move 3. To inspect the original three rounds, press lowercase **l** and return with **Esc**. |
| Snake result | **Enter** | Two workers reported different closing balances for the same Treasury statement. Which one was right? |
| Treasury answers | **Enter** | This Mac reads the saved daily rows, calculates the close and compares both answers. Scroll to see the saved instruction and how a fresh Archil worker independently checked the total. |

**Esc** returns to the selected row. **Tab** switches to Explore. Press **Enter** to read an included article, **Esc** to leave it, then **Tab** to return. Press **q** to quit.

The recordings and calculation work offline after installation. They use no credits. The game trace comes from the standalone verifier. The local calculation checks the [saved inputs and receipts](desktop/receipts/README.md) against each other. Compare the amounts yourself with the [original Treasury statement](https://fiscaldata.treasury.gov/static-data/published-reports/dts/DailyTreasuryStatement_20241211.pdf). To try failure and recovery on disposable copies, run `python3 -B desktop/test/first-minute.py` from the repository root.

## Play and resume Snake on your Archil account

Start in the checkout after installing the desktop dependencies above.

1. Sign in to the [Archil console](https://console.archil.com/) and choose your personal account or organization. Under **Disks**, choose a Disk for this demo or create an Archil-managed Disk. Open the Disk details and copy its **Disk ID** (starts with `dsk-`) and full Archil region code. Use a [region with sandbox support](https://docs.archil.com/reference/regions), such as `aws-us-east-1`.
2. In the same account or organization, go to **API Keys → Create API Key** and choose the Disk's region. Use the resulting regional API key in the next step. [Archil authorization](https://docs.archil.com/concepts/authorization)
3. In Rex, from the repository root, install the app runtime and create a fresh library. When the prompt appears, paste the key and press **Return**. The terminal hides your input and writes the key to an owner-only file outside the checkout.

   ```sh
   npm ci --prefix apps
   export SIDEWORK_DATA_DIR="$(mktemp -d)"
   export SIDEWORK_ARCHIL_KEY_FILE="$SIDEWORK_DATA_DIR/archil-key"
   test -d "$SIDEWORK_DATA_DIR" && /bin/bash -c '
     umask 077
     IFS= read -rs -p "Paste the Archil API key, then press Return: " key
     printf "\n"
     test -n "$key" && printf "%s\n" "$key" > "$SIDEWORK_ARCHIL_KEY_FILE"
   '
   ```

4. Replace the region and Disk ID below with your values. Copy the full path printed by the third line. It already ends with `/snake`. Keep this Rex shell open to reuse the same library and settings.

   ```sh
   export ARCHIL_REGION='aws-us-east-1'
   export ARCHIL_DISK_ID='dsk-your-id'
   printf '%s/snake\n' "$(pwd -P)"
   test -s "$SIDEWORK_ARCHIL_KEY_FILE" && env -u ARCHIL_API_KEY \
     -u SIDEWORK_ARCHIL_MODULES -u SNAKE_ARCHIL_MODULES npm --prefix desktop start
   ```

5. In **Projects**, open **Set up Archil** with **Enter**. Look for the app runtime, key source, region and Disk ID. This checks local settings and file metadata only. Your account remains unchecked until you use it. To fix missing environment settings, quit and relaunch from the configured shell. Press **Esc** to return, then press **a**. When **Add a prepared app** appears, paste the printed folder path, then press **Enter** to register **Snake**. With **Snake** selected, press **Enter** to start the sandbox and open the browser on this Mac. Opening the app uses your Archil account. [Archil pricing](https://docs.archil.com/administration/billing)
6. Click **Right** once and wait for **Score 1**. Click **Up** once and wait for **Moves 2**. Click **Save progress**, wait for **Saved · moves 2**, and note the board and score. Return to the Snake card in Rex, press **s**, and wait for **Sandbox stopped**. Press **l** and scroll to the last save SHA-256 before that stop. Press **Esc** to leave run history.
7. Press **q**, then run the same start command from step 4. Select **Snake** and press **Enter** to resume. Copy the new preview address from the browser into a **new private window**. Compare the board and score with your save before touching the controls. Click **Right** once and check that the move count advances.
8. Return to the Snake card, press **s**, and wait for **Sandbox stopped**. Press **l** and scroll to **Saved file restored**. Its SHA-256 should match the one you noted after the first stop.
9. Each preview runs for up to five minutes after opening. If Rex shows **Stop unconfirmed**, close run history if open and retry **s**. If the stop remains unconfirmed, find the exact sandbox named in the trace under **Sandboxes** in the Archil console and stop it there. Stop ends compute and keeps the save on Disk. When finished with the demo, you can delete its stopped sandbox from the console. Keep any Disk whose contents you want to retain. [Archil sandbox lifecycle](https://docs.archil.com/compute/sandboxes/introduction#starting-and-stopping-sandboxes)

Use the same [prepared-app manifest and Projects flow](apps/README.md) to register another trusted app.

## Reopen your coding conversation alongside SideWork

This is optional. Use an existing conversation in a CLI installed and signed in on this Mac. Keep session links and transcripts private.

- **Codex picker.** Install the [Codex CLI](https://developers.openai.com/codex/cli) and check that `codex --version` works in Rex. Start or find a local Codex chat in the exact folder you registered, such as `snake`. In the open Snake card, close run history with **Esc** if it is visible. Press **g** and check the highlighted title or preview before pressing **Enter** to save the link. Press **g** again to resume the selected conversation in a Rex split. Check the resumed conversation before sending a new message. You can do this after stopping the sandbox while the card is still open.
- **No Codex match.** Check that the chat is saved locally in the registered folder and that Rex can find the CLI. You can start a chat from that folder or bind an existing local session by ID in the shell.
- **Claude Code.** Install [Claude Code](https://code.claude.com/docs/en/overview) and check `claude --version` in Rex. SideWork's picker lists Codex chats. For Claude Code, use the UUID of a saved local session. It is the filename stem of that session's [local transcript](https://code.claude.com/docs/en/sessions#where-transcripts-are-stored). SideWork's bind and resume arguments are covered by local tests. Signed-in Claude Code resume was outside this rehearsal.

For manual binding, quit SideWork with **q** after stopping the sandbox, and run **one** of the commands below from the checkout in the same Rex shell. Replace `UUID` with your session ID. For a local Codex thread, you can also use `'codex://threads/UUID'`.

```sh
node desktop/session-link.mjs bind-app "$(pwd -P)/snake" 'codex UUID'
node desktop/session-link.mjs bind-app "$(pwd -P)/snake" 'claude UUID'
```

Relaunch SideWork as in step 4. Open the Snake card as part of the live flow and press **g**. Rex runs `codex resume UUID` or `claude --resume UUID` from the registered project folder. To clear a wrong link, quit after stopping and run `node desktop/session-link.mjs unbind-app "$(pwd -P)/snake"`.
