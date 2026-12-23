# squirrel 🐿️

An offline Spotlight replacement for macOS. Press **⌘Space** anywhere to search your own snippets, notes and links, launch apps, do quick maths, convert times to UTC, format JSON, keep a todo list, and copy passwords behind a code.

- **Small:** a stdlib-only Python server, two HTML pages and about 200 lines of Swift. No dependencies to install.
- **Offline:** no cloud, no AI, no telemetry. Your data is one SQLite file, and passwords live in the macOS Keychain.
- **Fast:** every entry is kept in memory, so searching never touches the disk.

## What it does

| Type in the panel | You get | ↵ does |
|---|---|---|
| `docker clean` | Your saved snippets and notes, ranked (matches in the key count most) | Copies it |
| `calendar` | Saved links (any entry whose value is a URL) | Opens it in your browser |
| `dd` then **Tab**, then `api` | Steps into a group, matched by initials (`dd` → "**d**ev **d**ocs"), then searches inside it | Opens or copies |
| `safari`, `term`, `gc` | Installed apps, with their icons, also matched by initials (`gc` → Google Chrome) | Launches it |
| `23*4.5`, `(2+3)^2`, `1,200 / 7` | `= 103.5` | Copies the result |
| `9:30 am`, `5:50pm`, `17:50`, `9pm utc` | The time in your Mac's timezone converted to UTC, and the other way round | Copies the converted time |
| `{"a": [1, 2]}` (pasted) | The JSON formatted and coloured in a scrollable box | Copies it formatted (⌘↵: minified) |
| `todo` | Your todo list (see below). `todo buy milk` adds a task straight away. | Opens the list |
| `pass` | 🔒 passwords: enter your 4-character code, then pick one | Copies the password |

Things you use often move up the results.

There is also a full web UI at <http://localhost:4004> for adding, editing and deleting entries.

## Requirements

- A recent version of macOS.
- `python3`. The macOS one or Homebrew's both work.
- Xcode Command Line Tools (`xcode-select --install`), for `swiftc`.

## Install

```sh
git clone https://github.com/amandhakad/squirrel.git
cd squirrel
./install.sh
```

`install.sh` builds the panel app (`mac/Squirrel.app`) and sets two launchd agents to start at login:

| Agent | What it runs |
|---|---|
| `com.squirrel` | The server on `127.0.0.1:4004`. Restarted if it crashes. |
| `com.squirrel.spotlight` | The ⌘Space panel and the 🐿️ menu bar icon. Restarted after a crash, but stays closed if you choose Quit. |

Run `./install.sh` again after pulling changes. To remove squirrel from login items, run `./uninstall.sh`. Your data is kept.

### Free up ⌘Space

Apple Spotlight uses ⌘Space by default. Move it to ⌥Space so both work:

**System Settings → Keyboard → Keyboard Shortcuts… → Spotlight → Show Spotlight search** → press ⌥Space.

Then run `launchctl kickstart -k gui/$(id -u)/com.squirrel.spotlight` so squirrel can claim ⌘Space.

## Panel keys

| Key | Action |
|---|---|
| ↑ ↓ (or ⌃N ⌃P) | Move the selection |
| ↵ | Open the link or app, or copy the snippet, result or time |
| ⌘↵ | Copy, even for a link |
| Tab | Step into a group |
| ⌫ on an empty box | Leave the group |
| ⌘N | Add a new entry in the web UI (in passwords: add a password) |
| ⌘⌫ | In passwords: delete the selected password |
| Esc | Clear the search, then leave the group, then close |

## Todo list

Typing `todo` opens the list straight away. If an entry, app or group is also named "todo…", the list is shown as the top result instead, and ↵ opens it.

| Key | Action |
|---|---|
| Type, then ↵ | Add a task |
| ↵ on an empty box, ⌘D, or click the circle | Mark the selected task done or not done |
| ⌘E or double-click | Edit; ↵ saves, Esc cancels |
| ⌘⌫ | Delete; ⌘Z brings it back |
| ⌥↑ ⌥↓ | Move the task up or down |
| Esc, or ⌫ on an empty box | Back to search |

Open tasks are listed in your order. The 10 most recently finished show below them, struck through.

## Passwords

- **Where values are kept:** in the **macOS Keychain**, under the service name `squirrel-passwords`. `squirrel.db` only stores their names.
- **The first time** you open 🔒 passwords, you choose a code of exactly **4 letters or digits**, such as `ab12`. Case matters. It unlocks as soon as you type the 4th character.
- **Locking:** passwords lock again when the panel closes, or after 2 minutes without use.
- **Wrong codes:** after 5 wrong codes, squirrel locks for 30 seconds, then 60, 120 and so on, up to an hour.
- **Copying:** a copied password is marked as concealed, so clipboard managers such as Paste or Maccy skip it. It's cleared from the clipboard after 45 seconds if it's still there.
- **Display:** passwords are never shown on screen.

**What the code protects against:** someone glancing at your screen, or using your Mac for a moment. It is a lock on the panel, not encryption, because only 1.7 million codes are possible. Anyone already logged in to your macOS account can read the Keychain item directly. Use it for everyday passwords, not your most important ones.

**Forgot the code?** Run `sqlite3 squirrel.db "DELETE FROM settings WHERE k='pin'"` and set a new one. Your passwords stay in the Keychain.

## Security

- **The server** only listens on `127.0.0.1`, so other devices on your network can't reach it.
- **Requests from other websites:** writes are refused unless they come from squirrel's own pages, which stops a website you visit from changing your entries. The server also checks the hostname each request was sent to, which blocks a trick called DNS rebinding that could otherwise let a website read your entries.
- **The calculator** reads only numbers and arithmetic. It never runs typed text as Python.
- **The panel app** needs no special permissions. Its hotkey only sees ⌘Space, not your other keystrokes. It only opens `http(s)` links and `.app` bundles, and only ever shows squirrel's own page.
- **Files** squirrel creates (the database and the log) are readable only by your user account.

## Where things live

| Path | What |
|---|---|
| `squirrel.db` | Your entries, groups, todos, how often each is used, and password names. Not committed to git. |
| `squirrel.log` | Server output. Not committed to git. |
| Keychain → `squirrel-passwords` | Password values |
| `~/Library/LaunchAgents/com.squirrel*.plist` | Login items, generated by `install.sh` |

To back up, copy `squirrel.db`. To move to a new Mac, copy it into the clone before running `install.sh`. Passwords don't move with it; they're in the Keychain.

## Configuration

These environment variables are read by `app.py`:

| Variable | Default | |
|---|---|---|
| `SQUIRREL_PORT` | `4004` | If you change it, also change `PAGE` and `WEB_UI` in `mac/main.swift` |
| `SQUIRREL_DB` | `./squirrel.db` | |
| `SQUIRREL_KC` | `squirrel-passwords` | Keychain service name |

## How it fits together

```
⌘Space ─▶ Squirrel.app (Swift: hotkey, floating panel, clipboard, app icons)
              │  shows http://127.0.0.1:4004/spotlight in a WKWebView
              ▼
          app.py (Python stdlib: ranking, apps, calculator, times, todos, passwords)
              │
              ├─ squirrel.db (SQLite)
              └─ macOS Keychain (password values, via /usr/bin/security)
```

All search logic is in `app.py`. The panel (`spotlight.html`) and the web UI (`index.html`) only display what it returns. After editing `app.py`, restart the server:

```sh
launchctl kickstart -k gui/$(id -u)/com.squirrel
```

Changes to the HTML pages take effect when the page is next loaded. For the panel, that means restarting it with `launchctl kickstart -k gui/$(id -u)/com.squirrel.spotlight`. After changing `mac/main.swift`, run `./install.sh` again.

### HTTP API

| Method and path | |
|---|---|
| `GET /api/spot?q=&grp=` | Everything the panel shows, ranked |
| `GET /api/search?q=&links=1&grp=` | Search entries only |
| `GET /api/groups?links=1` | Groups, with how many entries each has and how often they're used |
| `POST /api/items` `{id?, key, value, grp}` | Create, or update if `id` is given |
| `POST /api/items/<id>/hit` · `/delete` | Count a use · delete |
| `POST /api/apps/hit` `{path}` | Count an app launch |
| `GET /api/todos` | Open todos, then the 10 most recently finished |
| `POST /api/todos` `{text, done?}` | Add a todo |
| `POST /api/todos/<id>` `{text?, done?}` · `/delete` · `/move` `{dir}` | Edit or mark done · delete · move up (`-1`) or down (`1`) |
| `POST /api/pass/status · unlock · list · get · add · delete` | Passwords. Every action except `status` and `unlock` needs the token that `unlock` returns. |
