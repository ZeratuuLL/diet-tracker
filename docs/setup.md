# Set up Diet Tracker

One person runs it on one desktop. Steps 1 to 4 are enough to start logging in a browser; the
rest is optional.

## 1. What you need

- **A Mac.** On another system the server starts, but it cannot run a chat turn yet.
- **[uv](https://docs.astral.sh/uv/getting-started/installation/)**, which provides Python 3.12
  and the Python packages.
- **At least one chat command-line tool, installed and signed in.** No API key is used.
  - [Claude Code](https://code.claude.com/docs/en/setup) 2.1.257 or later: `claude auth login`
  - [Codex](https://developers.openai.com/codex/cli): `codex login`

`uv`, `claude` and `codex` must be on the `PATH` of the terminal that starts the server.

## 2. Get it and check the desktop

```bash
git clone https://github.com/<owner>/<repo>.git diet-tracker
cd diet-tracker
bin/setup-check
```

`<owner>/<repo>` is the GitHub repository you get Diet Tracker from. Skip the first two lines if
you already have a copy. Run every command in this guide from its top folder.

The check changes nothing. It marks each item `[found]` or `[missing]` with the fix, says whether
this desktop is ready, and prints the command that starts the server and the address to open.
Phone access and building the iPhone app are optional and do not count.

## 3. Start and open it

```bash
bin/diet serve
```

The first start downloads the Python packages. The server is ready when it prints
`Diet Tracker server listening on http://127.0.0.1:8490`. Leave it running and open
<http://127.0.0.1:8490/>. Ctrl-C stops it.

**Another folder or port.** Records are kept in `~/Library/Application Support/Diet Tracker` and
the port is 8490 unless you choose otherwise. Give the check and the server the same values, and
use them at every start: another folder has other records.

```bash
bin/setup-check --home "<folder>" --port <port>
DIET_TRACKER_HOME="<folder>" bin/diet serve --port <port>
```

Use the full path of a folder that holds nothing else and is outside the repository. The server
creates it, and makes it readable by you only. The address is then `http://127.0.0.1:<port>/`.

**After an update.** If the server ends with "These records are version 1", or another number below the one it names, they
were saved by an earlier version and have to be converted once. With the same folder as the server, run
`bin/diet convert`. It says what it needs from you, keeps a backup, and changes nothing unless it can
convert everything. See
[Converting older records](../packages/diet/README.md#converting-older-records).

## 4. Log something

1. Press **New chat**. Choose the backend (Claude Code or Codex) and pick a model from its list; the
   effort is then filled in and can be changed.
2. Send, for example, `For breakfast I had two boiled eggs.` The reply gives the saved numbers,
   under a line that says "Tool Log food succeeded".
3. Open **Dashboard**, beside the chat list. The eggs are in today's list and totals.

Correct or delete a record by saying so in any chat. To print the saved records, in another
terminal and with the same folder as the server:

```bash
DIET_TRACKER_HOME="<folder>" bin/diet records     # without DIET_TRACKER_HOME for the default folder
```

## 5. Use it on your phone

The server answers only on the desktop itself. [Tailscale](https://tailscale.com/download) gives
your own devices a private `https` address for it. The desktop must be awake and the server
running while you use the phone.

1. Install Tailscale on the desktop and the phone and sign in to the same network. The desktop's
   full name looks like `<device>.<tailnet>.ts.net`; its Tailscale menu shows it. If your
   terminal has no `tailscale` command, use
   `/Applications/Tailscale.app/Contents/MacOS/Tailscale` in its place.
2. See which HTTPS ports are taken, then give the server an unused one, for example 8445. The
   last number is the server's own port.

   ```bash
   tailscale serve status
   tailscale serve --bg --https=8445 http://127.0.0.1:8490
   ```

   If Tailscale asks you to turn on HTTPS or Serve, follow its link first.
3. Start the server with that name allowed. Without it the phone is refused.

   ```bash
   bin/diet serve --allow-host <device>.<tailnet>.ts.net
   ```

4. On the phone, with Tailscale connected, open `https://<device>.<tailnet>.ts.net:8445/` in the
   browser, or enter it in the iPhone app.

Use Serve, never Funnel: Funnel opens an address to the whole internet, and Diet Tracker has no
login. Anyone your Tailscale network lets reach this address can read and change the records.

The address stays after a restart. To remove it: `tailscale serve --https=8445 off`

## 6. Install the iPhone app

The app is not in the App Store. [Sidelight](https://github.com/second-light/Sidelight), a free
desktop program, signs it with your Apple ID, installs it and keeps it up to date. The app needs
iOS 17.4 or later. Follow Sidelight's own
[quick start](https://github.com/second-light/Sidelight/blob/main/docs/quick-start.md) for the
first connection, Developer Mode and trusting the app.

There are two apps. Most people need only the first; both can be installed together.

| App | In Sidelight, press **Paste a link** and paste |
| --- | --- |
| **Diet Tracker**, the released app | `https://github.com/<owner>/<repo>` |
| **Diet Tracker Test**, builds to try before a release | `https://raw.githubusercontent.com/<owner>/<repo>/test/packages/ios/test-source.json` |

- For the released app leave **Use test versions** off. If Sidelight offers only test versions, no
  release has been published yet.
- On the install page keep the **Updates from** row on and switch on **Auto Refresh**, then press
  **Install**. Sidelight looks for a new version every 6 hours.
- Without a link, drop an `.ipa` file on Sidelight's window: one downloaded from the repository's
  releases, or one you [built yourself](../packages/ios/README.md). It is not updated by itself.
- Sidelight reads GitHub without signing in, so links work only for a public repository. If you
  publish your own copy, use its `<owner>/<repo>`.

Limits of a free Apple account:

- A phone holds at most 3 sideloaded apps, whatever they are and counted across all free
  accounts. Each of the two Diet Tracker apps counts as one.
- An app stops opening 7 days after it was signed. Auto Refresh renews it before that, as long as
  Sidelight is running and can reach the phone now and then.

On first launch, enter the `https` address from step 5, with its port. Each app keeps its own
address. Give the test app [a server of its own](../packages/ios/README.md#two-apps), or it works
on your real records.

## 7. Your data

- Records and chats are in the records folder on this desktop, readable by your user account
  only. Nothing is stored in the repository. Copy the folder while the server is stopped to back
  it up.
- The chat tool you choose sends your messages, and the records it looks up to answer them, to
  its provider (Anthropic for Claude Code, OpenAI for Codex) under your account with them. The
  provider decides how long it keeps them. Each tool also keeps its own copy of a chat on this
  desktop.
- Deleting a chat moves it to `trash` in the records folder. The records saved from it stay.

## 8. Keep it running (optional)

By default the server runs until you close its terminal. macOS can start it when you log in and
restart it if it fails. Keep the repository outside Documents, Desktop and Downloads for this,
because macOS may block a background program from reading those. Stop a server you started by hand
first.

Set the first three lines, then run all of it from the repository's top folder. Without phone
access, remove the line with `--allow-host`.

```bash
records="$HOME/Library/Application Support/Diet Tracker"
port=8490
host="<device>.<tailnet>.ts.net"
tools=$(for tool in uv claude codex; do dirname "$(command -v $tool)"; done | sort -u | paste -sd : -)
mkdir -p ~/Library/LaunchAgents
cat > ~/Library/LaunchAgents/local.diet-tracker.plist <<END
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.diet-tracker</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PWD/bin/diet</string><string>serve</string>
    <string>--port</string><string>$port</string>
    <string>--allow-host</string><string>$host</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>DIET_TRACKER_HOME</key><string>$records</string>
    <key>PATH</key><string>$tools:/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>ExitTimeOut</key><integer>30</integer>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/diet-tracker.log</string>
</dict>
</plist>
END
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.diet-tracker.plist
```

If the page does not open, the reason is in `~/Library/Logs/diet-tracker.log`.

```bash
launchctl kickstart -k gui/$(id -u)/local.diet-tracker      # restart it
launchctl bootout gui/$(id -u)/local.diet-tracker           # stop it; to remove it, also delete the file
```

## 9. Update

Run `git pull` in the repository, then restart the server. A running reply is saved as
interrupted. Records and chats stay. The iPhone app updates through Sidelight.

## If something does not work

| What you see | What to do |
| --- | --- |
| `Diet Tracker needs uv`, or a backend that is not installed | Run `bin/setup-check`; add the tool's folder to `PATH` and restart the server |
| `login required`, or a backend that is not logged in | Sign in with `claude auth login` or `codex login`, then send the message again |
| `Cannot listen on 127.0.0.1:…` | The port is in use. Choose another with `--port` |
| `Another Diet Tracker server is already using …` | That folder's server is already running. Use it, or stop it first |
| The phone cannot connect | Check that Tailscale is connected on both, that the server runs with `--allow-host` and that the address has the port of `tailscale serve status` |
| Sidelight says there is no page, or it is private | The repository is not public, or `<owner>/<repo>` is wrong. Drop the `.ipa` on its window instead |
