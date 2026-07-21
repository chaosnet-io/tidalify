# macOS Shortcut: "Play in TIDAL"

Goal: in the Slack **desktop** app, copy a Spotify link, hit one hotkey, and the
track opens in your running TIDAL. (Share sheets aren't reliable from Slack
desktop, so this uses the clipboard.)

## Build it (about 2 minutes)

1. Open **Shortcuts.app** → **File ▸ New Shortcut**. Name it **Play in TIDAL**.
2. Search the actions list for **Run Shell Script** and drag it in.
3. Configure that action:
   - **Shell:** `zsh`
   - **Pass Input:** `to stdin` (it's ignored — we read the clipboard directly)
   - **Script:** paste exactly:
     ```sh
     "$HOME/personal/tidalify/tidalify" "$(pbpaste)"
     ```
4. Click the shortcut's ⓘ (details) panel → **Add Keyboard Shortcut** →
   press e.g. **⌃⌥⌘T**.

## Use it

In Slack: right-click the Spotify link (or the song card) → **Copy Link** →
press **⌃⌥⌘T**. TIDAL jumps to the track.

## If nothing happens

Run the same command in Terminal to see the error:
```sh
"$HOME/personal/tidalify/tidalify" "$(pbpaste)"
```
- `No Spotify link found` → the clipboard didn't contain a Spotify URL.
- First run may prompt to allow Shortcuts to run shell scripts / control the
  app — approve it in **System Settings ▸ Privacy & Security**.

## iPhone bonus

Shortcuts sync to iOS. There, add a **Share Sheet** version instead: set the
shortcut to *Receive URLs from Share Sheet*, feed the input to the same logic
via the Odesli step, and it appears in Slack's iOS share menu. (The shell-script
action is macOS-only, so the iOS variant calls the Odesli API with a
*Get Contents of URL* action — ask if you want that built out.)
