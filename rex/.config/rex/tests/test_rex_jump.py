"""Run: uv run --with pytest python -m pytest -q rex/.config/rex/tests/test_rex_jump.py"""

from __future__ import annotations

import re
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[3] / ".local" / "bin" / "rex-jump"


@pytest.fixture(scope="module")
def mod():
    loader = SourceFileLoader("rex_jump", str(SCRIPT_PATH))
    spec = spec_from_loader("rex_jump", loader)
    assert spec and spec.loader
    module = module_from_spec(spec)
    sys.modules["rex_jump"] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


def pane(block, **kw):
    return {"block_id": block, "home": "/Users/me", "states": {}, **kw}


DATA = {"sessions": [
    {"session_id": "session:a", "label": "work", "tabs": [
        {"window_id": "window:1", "label": "Window 0123abcd", "focused_block_id": "block:1", "panes": [
            pane("block:1", cwd="/Users/me/src/api", program="claude", title="Fix login",
                 states=[{"state": "working"}, {"id": "pi.ask", "state": "blocked"}]),
        ]},
        {"window_id": "window:2", "label": "Deploy", "focused_block_id": "block:board", "panes": [
            pane("block:2", cwd="/Users/me/infra", program="-zsh", title="logs", states=[{"state": "done"}]),
            pane("block:board", program="rex-jump"),
        ]},
    ]},
    {"session_id": "session:b", "label": "notes", "tabs": [
        {"window_id": "window:3", "label": "Window 89abcdef", "focused_block_id": "block:3", "panes": [
            pane("block:3", cwd="/Users/me/journal", program="zsh", title="",
                 states=[{"id": "rex.snooze", "state": "idle"}, {"state": "done"}]),
        ]},
    ]},
    {"session_id": "session:empty", "label": "empty", "tabs": {}},
]}


def plain(lines):
    return [re.sub(r"\033\[[0-9;]*m", "", line) for line in lines]


def test_tabs_describe_what_is_running_not_default_names(mod):
    one, two, three = mod.build_tabs(DATA, me="block:board")
    # A default-named tab leads with project and program; the title is detail.
    assert (one.name, one.detail, one.state) == ("api · claude", "Fix login · ~/src/api", "blocked")
    # A named tab keeps its name; the board's own pane is ignored and marks the current tab.
    assert (two.name, two.detail, two.state, two.current) == ("Deploy", "~/infra · logs", "done", True)
    assert (three.name, three.detail, three.state, three.current) == ("journal", "~/journal", "snoozed", False)


def test_labels_are_stable_and_freed_ones_are_reused_last(mod):
    first, freed = mod.assign_labels(["w1", "w2", "w3"], {})
    assert (first, freed) == ({"w1": "a", "w2": "s", "w3": "d"}, [])
    # w2 closed, w4 opened: survivors keep their keys; "s" rests while unused keys remain.
    second, freed = mod.assign_labels(["w1", "w3", "w4"], first)
    assert (second, freed) == ({"w1": "a", "w3": "d", "w4": "f"}, ["s"])
    # One-key labels are reused, oldest first, before any tab is pushed to two keys.
    ids = [f"n{i}" for i in range(19)]
    third, freed = mod.assign_labels(ids, {"n0": "a"}, ["g", "s"])
    assert third["n17"] == "g" and third["n18"] == "s" and freed == []
    assert all(len(label) == 1 for label in third.values())


def test_labels_are_unambiguous_past_one_key(mod):
    labels = mod.assign_labels([f"w{i}" for i in range(60)], {"w5": "bogus", "w6": "a"})[0].values()
    assert len(set(labels)) == 60
    singles = {label for label in labels if len(label) == 1}
    assert not any(label[0] in singles for label in labels if len(label) == 2)


def test_labels_file_round_trips_and_reads_the_first_format(mod, tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "STATE_DIR", tmp_path)
    monkeypatch.setattr(mod, "LABELS_FILE", tmp_path / "labels.json")
    assert mod.load_labels() == ({}, [])
    mod.save_labels({"w1": "a"}, ["s"])
    assert mod.load_labels() == ({"w1": "a"}, ["s"])
    (tmp_path / "labels.json").write_text('{"w1": "a"}')
    assert mod.load_labels() == ({"w1": "a"}, [])


def board(mod, n=3, sessions=1):
    tabs = [mod.Tab(f"session:{i * sessions // n}", f"work{i * sessions // n}", f"window:{i}", f"tab{i}", f"~/dir{i} · prog{i}")
            for i in range(n)]
    return mod.Board(tabs, mod.assign_labels([t.window_id for t in tabs], {})[0]), tabs


def test_one_key_jumps(mod):
    b, tabs = board(mod)
    assert b.press("s") is tabs[1]
    assert b.press("p") is None  # unknown label
    assert b.press("esc") == "quit"


def test_two_key_prefix_shows_only_its_tabs(mod):
    b, tabs = board(mod, 25)
    b.scroll = 1
    assert b.press("z") is None and b.pending == "z"
    assert b.visible() == tabs[19:]  # 19 one-key labels, then za..zh
    text = "\n".join(plain(mod.render(b, 80, 8)))
    assert "tab24" in text and "tab0 " not in text  # matches are on screen even if they were scrolled away
    assert b.press("esc") is None and b.pending == "" and b.scroll == 1  # esc cancels the prefix, keeps the view
    b.press("z")
    assert b.press("s") is tabs[20]


def test_search_waits_for_enter(mod):
    b, tabs = board(mod, 12)
    assert b.press("/") is None and b.searching
    for key in "10":
        assert b.press(key) is None  # one match left, still no jump
    assert b.visible() == [tabs[10]]
    assert b.press("enter") is tabs[10]
    b.press("backspace")
    assert [t.name for t in b.visible()] == ["tab1", "tab10", "tab11"]
    b.press("down")
    assert b.press("enter") is tabs[10]
    b.query = ""
    assert b.press("backspace") is None and not b.searching


def test_search_covers_every_pane_and_says_which_matched(mod):
    data = {"sessions": [{"session_id": "session:a", "label": "work", "tabs": [
        {"window_id": "window:1", "label": "Deploy", "focused_block_id": "block:1", "panes": [
            pane("block:1", cwd="/Users/me/infra", program="zsh"),
            pane("block:2", cwd="/Users/me/infra/logs", program="tail", title="prod errors"),
        ]}]}]}
    tabs = mod.build_tabs(data)
    assert mod.matches(tabs, "WORK tail") == tabs and mod.matches(tabs, "tail journal") == []
    b = mod.Board(tabs, {"window:1": "a"}, searching=True)
    b.query = "errors"
    assert "pane: ~/infra/logs · tail · prod errors" in "\n".join(plain(mod.render(b, 100, 10)))


def test_every_tab_is_reachable_by_scrolling(mod):
    b, tabs = board(mod, 40, sessions=3)
    seen, pages = set(), 0
    while True:
        lines = plain(mod.render(b, 40, 12))
        assert len(lines) <= 12 and all(len(line) <= 40 for line in lines)
        assert lines[0].strip().startswith("work")  # every column says which session it is in
        seen |= {t.name for t in tabs if any(f" {t.name} " in line + " " for line in lines)}
        before = b.scroll
        b.press("down")
        mod.render(b, 40, 12)
        pages += 1
        if b.scroll == before:
            break
    assert seen == {t.name for t in tabs} and pages > 1
    assert "column" in lines[-1] and "scroll" in plain(mod.render(b, 60, 12))[-1]


def test_board_opens_at_the_current_tab_and_keeps_the_search_highlight_in_view(mod):
    b, tabs = board(mod, 40)
    tabs[30].current = True
    assert "tab30 (here)" in "\n".join(plain(mod.render(b, 40, 12)))
    b.press("/")
    for _ in range(35):
        b.press("down")
    assert "tab35" in "\n".join(plain(mod.render(b, 40, 12)))


def test_wide_pane_uses_columns(mod):
    b, _ = board(mod, 40)
    lines = plain(mod.render(b, 120, 20))
    assert len(lines) <= 20 and all(len(line) <= 120 for line in lines)
    text = "\n".join(lines)
    assert " a    tab0" in text and "tab39" in text and "column" not in text


def test_keys_typed_together_are_all_read(mod):
    assert mod.parse_keys("pi") == ["p", "i"]
    assert mod.parse_keys("\033[Ba\r") == ["down", "a", "enter"]
    assert mod.parse_keys("\033[6~\033[5~k") == ["pgdn", "pgup", "k"]
    assert mod.parse_keys("\033OAk") == ["up", "k"]
    assert mod.parse_keys("\033") == ["esc"]
    # A key the board doesn't use is skipped whole; the keys after it still count.
    assert mod.parse_keys("\033[Ck") == ["k"]
    assert mod.parse_keys("\033[1;5Dk") == ["k"]
    assert mod.parse_keys("\033xk") == ["k"]


@pytest.fixture
def hints(mod, tmp_path, monkeypatch):
    """Record renames instead of sending them; `ok[0] = False` makes them fail."""
    monkeypatch.setattr(mod, "STATE_DIR", tmp_path)
    monkeypatch.setattr(mod, "HINTED_FILE", tmp_path / "hinted.json")
    sent, ok = [], [True]
    monkeypatch.setattr(mod, "rename", lambda items, lock=None: sent.append(items) or ok[0])
    monkeypatch.setattr(mod.subprocess, "Popen", lambda *a, **kw: sent.append(("helper", a[0][-2:])))
    return sent, ok, tmp_path / "hinted.json"


def test_one_call_reads_the_tabs_and_labels_the_ones_it_knows(mod, hints, monkeypatch):
    sent, _, saved = hints
    monkeypatch.setattr(mod, "LABELS_FILE", saved.with_name("labels.json"))
    mod.save_labels({"window:1": "a", "window:2": "zk", "window:closed": "s"}, [])

    def fake(labels, lock, me):
        sent.append(("gather", labels))
        return {**DATA, "hinted": {"window:1": "[a] api · claude", "window:2": "[zk] Deploy"}}

    monkeypatch.setattr(mod, "gather_and_hint", fake)
    board = mod.load_board(save=True, compact=True, hint_lock=object())
    # The helper that survives a closed pane starts before any tab is renamed.
    assert sent[0] == ("helper", ["restore", "--wait"])
    assert sent[1] == ("gather", {"window:1": "a", "window:2": "zk", "window:closed": "s"})
    # Only the tab that had no label yet needs a second call.
    new = board.labels["window:3"]
    assert sent[2:] == [[{"window_id": "window:3", "expect": "Window 89abcdef", "label": f"[{new}] journal"}]]
    assert mod.load_hinted()["window:3"] == {"hint": f"[{new}] journal", "label": ""}


def test_hints_go_on_the_tabs_and_real_names_come_back(mod, hints):
    sent, ok, saved = hints
    tabs = mod.build_tabs(DATA, me="block:board")
    labels = {"window:1": "a", "window:2": "zk"}  # window:3 has no label yet
    saved.write_text('{"window:1": {"hint": "[a] api", "label": ""}}')  # as the first call left it
    # The first call named one tab differently and missed the other: both are put right.
    mod.finish_hints(tabs, labels, {"window:1": "[a] api"}, None)
    # Each rename only applies while the tab still has the name that was read or set.
    assert sent[0] == [
        {"window_id": "window:1", "expect": "[a] api", "label": "[a] api · claude"},
        {"window_id": "window:2", "expect": "Deploy", "label": "[zk] Deploy"},
    ]
    mod.finish_hints(tabs, labels, {"window:1": "[a] api · claude", "window:2": "[zk] Deploy"}, None)
    assert len(sent) == 1  # nothing left to do
    assert saved.exists()  # survives a kill, so the next run can repair
    ok[0] = False
    assert mod.restore_names() is False and saved.exists()  # a failed restore keeps the real names
    ok[0] = True
    assert mod.restore_names() is True and not saved.exists()
    # Only a tab still showing its hint is renamed back; a default-named tab gets an empty
    # name, which gives it Rex's default.
    assert sorted(sent[-1], key=lambda i: i["window_id"]) == [
        {"window_id": "window:1", "expect": "[a] api · claude", "label": ""},
        {"window_id": "window:2", "expect": "[zk] Deploy", "label": "Deploy"},
    ]
    assert mod.restore_names() is True and sent[-1] == []  # nothing left to put back


def test_tabs_hinted_by_another_strip_are_read_by_their_real_names(mod, hints):
    _, _, saved = hints
    saved.write_text('{"window:1": {"hint": "[a] api · claude", "label": ""}, "window:2": {"hint": "[zk] Deploy", "label": "Deploy"}}')
    data = {"sessions": [{"session_id": "session:a", "label": "work", "tabs": [
        {"window_id": "window:1", "label": "[a] api · claude", "focused_block_id": "block:1",
         "panes": [pane("block:1", cwd="/Users/me/src/api", program="claude")]},
        {"window_id": "window:2", "label": "Renamed by hand", "focused_block_id": "block:2", "panes": [pane("block:2")]},
    ]}]}
    one, two = mod.build_tabs(mod.unhint(data))
    assert one.name == "api · claude" and mod.DEFAULT_TAB_NAME.match(one.label)  # not "[a] ..."
    assert two.name == "Renamed by hand"  # no longer the hint, so left as it is
    assert saved.exists()  # reading never renames or clears anything


def test_a_broken_hints_file_is_ignored(mod, hints):
    _, _, saved = hints
    for text in ("[1, 2]", "not json", '{"window:1": "old format"}'):
        saved.write_text(text)
        assert mod.unhint({"sessions": []}) == {"sessions": []}
        assert mod.restore_names() is True


def test_an_unreadable_session_keeps_its_tabs_labels(mod, tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "STATE_DIR", tmp_path)
    monkeypatch.setattr(mod, "LABELS_FILE", tmp_path / "labels.json")
    monkeypatch.setattr(mod, "HINTED_FILE", tmp_path / "hinted.json")
    mod.save_labels({"window:1": "a", "window:hidden": "s"}, [])
    seen = {"session_id": "session:a", "label": "work", "tabs": [
        {"window_id": "window:1", "label": "One", "panes": {}}, {"window_id": "window:new", "label": "New", "panes": {}}]}
    monkeypatch.setattr(mod, "gather", lambda: {"sessions": [seen, {"session_id": "session:b", "label": "b", "tabs": {}, "unread": True}]})
    b = mod.load_board(save=True)
    assert b.labels["window:new"] == "d"  # "s" still belongs to the tab that couldn't be read
    assert mod.load_labels()[0]["window:hidden"] == "s"
    monkeypatch.setattr(mod, "gather", lambda: {"sessions": [seen]})
    mod.load_board(save=True)
    assert "window:hidden" not in mod.load_labels()[0]  # readable and gone: now it has closed


def test_wide_names_fit_the_pane(mod):
    tabs = [mod.Tab("session:a", "作業", f"window:{i}", "日本語のタブ名前です" * 3, "~/プロジェクト · 🚀 claude") for i in range(3)]
    b = mod.Board(tabs, mod.assign_labels([t.window_id for t in tabs], {})[0])
    for line in plain(mod.render(b, 40, 10)):
        assert mod.cells(line) <= 40
    assert mod.cells(mod.clip("日本語", 4)) <= 4 and mod.clip("abc", 3) == "abc"


def test_strip_is_one_line_until_asked_for_the_board(mod):
    b, tabs = board(mod, 25)
    b.compact = True
    assert len(mod.render(b, 60, 3)) == 1 and "press a tab's label" in plain(mod.render(b, 60, 3))[0]
    assert b.press("z") is None and "second key" in plain(mod.render(b, 60, 3))[0]
    assert b.press("s") is tabs[20] and b.compact
    b.press("down")
    b.press("?")
    assert not b.compact and b.scroll is None  # arrows in the strip don't move the board
    assert "tab0" in "\n".join(plain(mod.render(b, 120, 20)))
    b.compact = True
    b.press("/")
    assert b.searching and not b.compact


def test_a_strip_nobody_types_into_gives_up(mod, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(mod, "read_keys", lambda fd: clock.__setitem__(0, clock[0] + 0.5) or [])
    monkeypatch.setattr(mod.sys, "stdout", __import__("io").StringIO())
    tabs = mod.build_tabs(DATA)
    assert mod.run_ui(mod.Board(tabs, {}, compact=True), None, 0, idle=20) == 0
    assert 20 < clock[0] < 22
    clock[0] = 0.0
    assert mod.run_ui(mod.Board(tabs, {}), None, 0, idle=20) == 0  # the board is given longer
    assert 60 < clock[0] < 62


def test_the_labeller_waits_for_the_strip_to_go(mod, tmp_path, monkeypatch):
    import threading
    monkeypatch.setattr(mod, "STATE_DIR", tmp_path)
    monkeypatch.setattr(mod, "pane_exists", lambda pane: True)
    path = tmp_path / "run.alive"
    mod.wait_for_strip(path, "block:1", patience=0.05)  # it never shows up: don't wait for ever
    strip = mod.announce(path)
    waiter = threading.Thread(target=mod.wait_for_strip, args=(path, "block:1"))
    waiter.start()
    waiter.join(0.2)
    assert waiter.is_alive()  # the strip is up, so the labels stay
    strip.close()
    waiter.join(2)
    assert not waiter.is_alive()
    mod.wait_for_strip(path, "block:1", patience=60)  # it came and went before anyone looked


def test_the_labeller_stops_a_strip_that_lost_its_pane(mod, tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "STATE_DIR", tmp_path)
    answers = iter([False, None, False, True, False, False])  # only two misses in a row count
    asked, killed = [], []
    monkeypatch.setattr(mod, "pane_exists", lambda pane: asked.append(pane) or next(answers))
    monkeypatch.setattr(mod.os, "kill", lambda pid, sig: killed.append((pid, sig)))
    path = tmp_path / "run.alive"
    strip = mod.announce(path)
    mod.wait_for_strip(path, "block:1", check_every=0.01)
    assert len(asked) == 6 and killed == [(mod.os.getpid(), mod.signal.SIGTERM)]
    strip.close()
