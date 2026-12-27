# Mission Control

`ctrl+a` `t` opens a panel with every agent, `ctrl+a` `g` the lane list and `ctrl+a` `d` the notes card. All three come from the Mission Control skill that claude-config installs under `~/.pi/agent/skills` or `~/.claude/skills`; `mcinspectorkeys.lua` only points Rex to it. The panel needs Rex 1.1.0-preview.4. On an older Rex or skill, or before `mcinspectorkeys.lua` is linked, `ctrl+a` `t` opens the mission picker instead.

To update a machine:

1. In claude-config: `git pull --ff-only && ./setup.sh --agent pi`
2. In this repo: `git pull --ff-only`
3. The first time only, link the new file beside the `init.lua` that is already linked. "File exists" means it is already there: `ln -s "$(dirname "$(readlink -f ~/.config/rex/init.lua)")/mcinspectorkeys.lua" ~/.config/rex/`
4. `rex config check && rex config reload`

# Rex jump

**Jump to Tab…** (`ctrl+a` then `s`) shows a label on every tab in every session, on the tab itself (`[k] Lightspeed`), and a small strip at the bottom waits for the key. Press the label to go there; Esc cancels. The tab names go back as soon as the strip closes. Labels are one key for the first 19 tabs and two keys (starting with `z x c v b n m`) after that. A tab keeps its label until it closes, and a closed tab's label is the last of its length to be handed out again. Keys typed while the strip is opening are kept, so `ctrl+a` `s` `k` in one burst works.

Press `?` to grow the strip into a board of every tab. Each row shows the tab's project, program, terminal title, and whether it is blocked, failed, finished, working or snoozed. After the first key of a two-key label, only its tabs are shown. Up and Down scroll when the board doesn't fit.

Press `/` to search session, name, directory, program and title of every pane in a tab. Enter goes to the highlighted match; Up and Down move it; Esc goes back.

`ctrl+a` `o` and `ctrl+a` `i` are Rex's own Back and Forward through visited panes, across tabs and sessions.

While the strip is open the tab names really are changed, so other apps attached to the same server see the labels too. The real names are saved first in `~/.local/share/rex-jump/hinted.json`. A tab is only renamed back while it still shows its label, so a name you change in the meantime is kept. A new pane takes Rex a moment to start, so the binding also starts `rex-jump hint` in the background, which labels the tabs straight away and puts the names back once the strip has gone, however it went. Labels can't stay up unattended: a strip that gets no key for 10 seconds closes (30 for the board), and if Rex no longer shows the strip's pane the names go back within a few seconds. If putting them back fails, the next jump or `rex-jump restore` does it, and until then `ctrl+a` `s` opens the board without relabelling anything. Only one strip runs at a time. On a remote context, or if the background process can't start, the strip does the labelling itself. A tab that is closed while labelled and then reopened with Undo Close keeps its label in its name, and a tab archived while labelled is saved under the labelled name.

Install `~/.local/bin/rex-jump`, `uv`, Python 3.11+ and `rex`. Labels are stored per host in `~/.local/share/rex-jump/labels.json` (override the directory with `REX_JUMP_DIR`). On a remote context the strip runs on that server and labels its tabs. `rex-jump list` prints the labelled tabs without assigning or renaming anything, and `rex-jump ui` without `--bar` opens the board without touching tab names.

# Rex archive

- **Archive This Tab…** shows the invoking tab and its programs before saving and closing it. The last tab is saved as a whole session. Switching focus while deciding does not retarget the action.
- **Restore Archived Work…** lists saved tabs and sessions without terminal output. A tab returns to its original session if it still exists; otherwise choose a session or create one.
- **Open Favorite…** focuses a live workspace or restores its latest linked archive. To favorite an existing archive, session, or tab, highlight it in **Manage Sessions & Archives…** and press **Ctrl-F**; press it again to unstar. Typing still searches. Stars survive restore and re-archive on that host. If a starred tab was archived with its parent session, opening it restores that session and selects the tab. A workspace closed outside the archiver shows as **Missing**, with the option to remove the star. Favorites live in `favorites.sqlite3` beside the archive directories; they are not synced by Git.
- **Manage Sessions & Archives…** opens the `fzf` browser with previews, bulk archive/restore, and trash. `rex-archive` still opens this browser from a shell.

Native prompts require [Rex custom UI](https://www.superlogical.com/rex/docs/customize/custom-ui) support (control API revision 17). Older installations and remote contexts offer the same scoped archive and restore flows in a terminal picker. In Manage, type normally to search, Tab to mark rows, Ctrl-A to review an archive, Ctrl-R to restore, and Ctrl-X to review trash. Destructive confirmations default to Cancel. Esc backs out. Install `~/.local/bin/rex-archive`, `uv`, Python 3.11+, and `rex` on the owner host; the browser also needs `fzf` with `transform` bindings. After updating the stowed config, run `rex config check && rex config reload`.

Archives are workspace snapshots, not suspended processes. They store pane directories, commands, layout and recent output under `~/.local/share/rex-archive` (override with `REX_ARCHIVE_DIR`). Only a Claude resume command with a matching saved conversation ID runs automatically. Ambiguous agent resumes and ordinary commands are staged for review, including when restoring older archives. On a partial restore, the snapshot stays available; inspect any newly created panes before retrying.

# Rex snooze

`Snooze Pane…` runs the picker, timer, and PTY operations on the server that
owns the selected pane. Type to search presets or existing snoozes, or enter a
time such as `45m`, `14:30`, or `30m check CI` to snooze the current pane. Use
Up/Down and Enter to select a row, or Enter to confirm the displayed custom time.
Select **Clear snooze on current pane** to unsnooze it. Esc closes the picker.

The Mac's Rex configuration routes remote acknowledgement to the `snooze_ack`
action on that server.

Each server needs `rex-snooze` at `~/.local/bin/rex-snooze`, `uv`, Python 3.11
or later, `rex`, and an `fzf` that supports the picker's `transform` bindings.
`fzf` 0.66.1 is known to work; Ubuntu's 0.44.1 does not. A dedicated binary at
`~/.local/share/rex-snooze/bin/fzf` takes precedence without changing the user's
system `fzf`. Daemon errors are appended to `~/.local/share/rex-snooze/daemon.log`.

For a server with **no existing Rex configuration**, install
`rex/.config/rex/snooze-owner.lua` as `~/.config/rex/init.lua` and run `rex config
check` and `rex config reload` on that server. If it already has a configuration,
add that action to the existing configuration instead of replacing it. Reload
the Mac configuration after changes too. Reloading does not restart the server.

A ringing reminder can be cleared explicitly with the attention jump or the
picker. Merely changing a session's remembered focus does not acknowledge it:
that does not prove a client visited the pane. On Linux, typing does not
implicitly acknowledge it, since devpts access times are not reliable input
signals. Existing macOS input-based acknowledgement remains best-effort.

State and the daemon currently assume the host's default Rex server. They do not
isolate multiple independent Rex server endpoints running under the same account.
