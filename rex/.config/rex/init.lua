-- Migrated from Herdr, Ghostty and iTerm2.

-- Herdr (prefix ctrl+a)
rex.bind("ctrl+a>shift+\\", "pane.split", { direction = "right" })
rex.bind("ctrl+a>-", "pane.split", { direction = "down" })
rex.bind("ctrl+a>z", "pane.zoom")
rex.bind("ctrl+a>x", "pane.close")
rex.bind("shift+cmd+up", "session.previous")
rex.bind("shift+cmd+down", "session.next")
rex.bind("shift+cmd+r", "client.tab.rename")

-- Ghostty
rex.bind("ctrl+shift+p", "client.palette.toggle")

-- iTerm2
rex.bind("shift+cmd+left", "client.tab.move", { direction = "backward" })
rex.bind("shift+cmd+right", "client.tab.move", { direction = "forward" })
rex.bind("shift+enter", "pane.send_key", { key = "ctrl+j" })

-- Hyper-F opens a new floating pane.
rex.bind("ctrl+alt+cmd+shift+f", "pane.new_floating")

-- Hyper-M toggles the floating window between minimized and shown.
rex.bind("ctrl+alt+cmd+shift+m", "pane.minimize_floating")

-- Hyper-\ toggles the global quick terminal from any app.
rex.bind("ctrl+alt+cmd+shift+\\", "client.quick_terminal.toggle")

-- Jump to the next pane that needs you: blocked first, then failed, then finished.
-- Scans every session's terminals via their program status (OSC 7501) records.
local TERMINAL = "com.superlogical.terminal"
local RANK = { blocked = 1, error = 2, failed = 2, done = 3 }
local SNOOZE_BOOTSTRAP = 'PATH="$HOME/.local/share/rex-snooze/bin:$HOME/.local/bin:$HOME/Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS:/opt/homebrew/bin:/usr/local/bin:$PATH"; export PATH; exec "$HOME/.local/bin/rex-snooze" "$@"'
-- Each app remembers where its current round of attention jumps began.
local attention_origins = {}

rex.action{
  name  = "jump_attention",
  title = "Jump to Pane Needing Attention",
  description = "Focus blocked, failed, then finished panes; return to where you started when none remain.",
  keywords = "agent blocked waiting attention inbox",
  run   = function(ctx, args)
    local listed = rex.call("session.list")
    local best, current
    for _, s in ipairs((listed and listed.sessions) or {}) do
      local blocks = rex.session.list_blocks{ session_id = s.session_id }
      for _, b in ipairs((blocks and blocks.blocks) or {}) do
        if b.block_id == ctx.block_id and b.placement == "placed" then
          current = { session_id = s.session_id, window_id = b.window_id, block_id = b.block_id }
        end
        if b.creator_name == TERMINAL and b.placement == "placed" and b.block_id ~= ctx.block_id then
          local st = rex.block.call(TERMINAL, "program_status", { block_id = b.block_id })
          local b_best, snooze_state
          for _, rec in ipairs((st and st.records) or {}) do
            if rec.id == "rex.snooze" then snooze_state = rec.state end
            local rank = RANK[rec.state]
            if rank and (b_best == nil or rank < b_best.rank) then
              b_best = { rank = rank, session_id = s.session_id, window_id = b.window_id, block_id = b.block_id, state = rec.state }
            end
          end
          if snooze_state ~= "idle" and b_best and (best == nil or b_best.rank < best.rank) then
            b_best.snooze_ack = (snooze_state == "blocked")
            best = b_best
          end
        end
      end
    end
    local key = ctx.client_id or "default"
    local returning = best == nil
    if returning then
      best = attention_origins[key]
      attention_origins[key] = nil
      if best == nil then
        rex.log("info", "nothing needs attention")
        return { found = false }
      end
    elseif attention_origins[key] == nil then
      attention_origins[key] = current
    end
    local _, err = rex.session.focus_block{ session_id = best.session_id, block_id = best.block_id }
    if err ~= nil then
      if returning then
        rex.log("info", "starting pane is no longer available: " .. tostring(err))
        return { found = false, returned = false }
      end
      error(err, 0)
    end
    -- The app keeps its own selected tab; server focus alone does not switch it.
    rex.client.queue("session.select", {
      session_id = best.session_id,
      window_id = best.window_id,
    })
    if best.snooze_ack then
      local ok, result, ack_err
      if ctx.server then
        -- rex.call follows the selected remote context; rex.exec would run here.
        ok, result, ack_err = pcall(rex.call, "client.action", { action = "snooze_ack", args = { block_id = best.block_id } })
        if ok and result and result.result and result.result.started == false then
          ack_err, result = result.result.error or "acknowledgement did not start", nil
        end
      elseif type(rex.exec) == "table" and rex.exec.start then
        ok, result, ack_err = pcall(rex.exec.start, { "/bin/sh", "-c", SNOOZE_BOOTSTRAP, "rex-snooze", "ack", "--ringing-only", best.block_id }, { detach = true })
      end
      if not ok or not result then rex.log("warn", "snooze acknowledgement failed: " .. tostring(ack_err or result)) end
    end
    return { found = not returning, returned = returning, state = best.state, block_id = best.block_id }
  end,
}
rex.bind("ctrl+a>ctrl+a", "jump_attention")

-- Open a CLI picker in a floating pane over the current tab; closes when the picker exits.
-- `created(block_id)`, if given, runs as soon as the pane exists.
local function open_float_picker(ctx, label, cmd, shell, bounds, created)
  local rect = bounds or { 0.08, 0.08, 0.84, 0.84 }
  local block_layout = rex.layout.block{
    flavor  = "com.superlogical.terminal.shell",
    label   = label,
    options = { command = cmd, shell = shell },
  }
  if type(rex.session.new_layer) == "function" then
    local ok, layer, err = pcall(rex.session.new_layer, {
      window_id = ctx.window_id,
      bounds    = rect,
      focus     = true,
      layout    = block_layout,
    })
    if ok and layer and layer.block_ids and layer.block_ids[1] then
      local block_id = layer.block_ids[1]
      if created then created(block_id) end
      return { block_id = block_id }
    end
    if ok and err ~= nil and not tostring(err):find("method_not_found", 1, true) then
      error(err, 0)
    end
  end
  -- Fallback for older servers without session.new_layer: keep focus=false on new_split so
  -- focus_block transitions focus onto the pane AFTER float_block creates its floating layer.
  local split, err = rex.session.new_split{
    anchor_id = ctx.block_id,
    direction = "horizontal",
    side      = "after",
    focus     = false,
    layout    = block_layout,
  }
  if err ~= nil then error(err, 0) end
  local block_id = split.block_ids[1]
  if created then created(block_id) end
  local _, ferr = rex.session.float_block{ block_id = block_id, bounds = rect }
  if ferr ~= nil then rex.log("warn", label .. ": couldn't float picker: " .. ferr) end
  rex.session.focus_block{ block_id = block_id }
  return { block_id = block_id }
end

-- Move the focused session to the top of the session list.
rex.action{
  name        = "move_session_to_top",
  title       = "Move Session to Top",
  description = "Move the focused session to the top of the session list.",
  category    = "Sessions",
  keywords    = "session move top pin first reorder sidebar",
  run         = function(ctx)
    local sid = ctx.session_id
    if not sid then error("Select a session to move it to the top.", 0) end
    local listed, err = rex.call("session.list")
    if err ~= nil then error(err, 0) end
    local first = listed and listed.sessions and listed.sessions[1]
    if not first or first.session_id == sid then
      return { moved = false, session_id = sid }
    end
    local _, merr = rex.call("session.move", {
      session_id        = sid,
      before_session_id = first.session_id,
    })
    if merr ~= nil then error(merr, 0) end
    return { moved = true, session_id = sid, before_session_id = first.session_id }
  end,
}

-- Snooze a pane for a duration and mark it blocked (OSC 7501) when due (rex/.local/bin/rex-snooze).
rex.action{
  name  = "snooze_pane",
  title = "Snooze Pane…",
  description = "Snooze a pane for a duration and mark it blocked when due (rex-snooze).",
  category = "Pane",
  keywords = "snooze defer remind timer later attention block pane rex-snooze",
  run   = function(ctx, args)
    -- Expand HOME on the server that owns the new terminal, not the Lua host.
    local cmd = { "/bin/sh", "-c", SNOOZE_BOOTSTRAP, "rex-snooze", "ui" }
    if ctx.session_id then cmd[#cmd + 1] = "-s"; cmd[#cmd + 1] = ctx.session_id end
    if ctx.block_id then cmd[#cmd + 1] = "-b"; cmd[#cmd + 1] = ctx.block_id end
    return open_float_picker(ctx, "rex-snooze", cmd, "none")
  end,
}

-- Jump: every tab in every session gets a home-row label, shown on the tab itself
-- while a small strip waits for the key (rex/.local/bin/rex-jump). ? grows the strip into a board.
local JUMP_BOOTSTRAP = 'PATH="$HOME/.local/bin:$HOME/Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS:/opt/homebrew/bin:/usr/local/bin:$PATH"; export PATH; exec "$HOME/.local/bin/rex-jump" "$@"'

rex.action{
  name  = "jump_to_tab",
  title = "Jump to Tab…",
  description = "Label every tab with one or two keys; press a label to go there, ? for the board, / to search (rex-jump).",
  category = "Sessions",
  keywords = "jump easymotion leap hint label switch tab board rex-jump",
  run   = function(ctx, args)
    local cmd = { "/bin/sh", "-c", JUMP_BOOTSTRAP, "rex-jump", "ui", "--bar", "--close-pane" }
    if ctx.client_id then cmd[#cmd + 1] = "--client"; cmd[#cmd + 1] = ctx.client_id end
    -- A new pane takes a moment to start, so label the tabs from a background process meanwhile.
    -- The strip waits for it (--hinted), and does the work itself if it never shows up.
    local ahead
    if not ctx.server and type(rex.exec) == "table" and rex.exec.start then
      cmd[#cmd + 1] = "--hinted"
      ahead = function(block_id)
        local ok, started, err = pcall(rex.exec.start, { "/bin/sh", "-c", JUMP_BOOTSTRAP, "rex-jump", "hint", "--pane", block_id }, { detach = true })
        if not ok or not started then rex.log("warn", "rex-jump: couldn't label tabs ahead: " .. tostring(err or started)) end
      end
    end
    return open_float_picker(ctx, "rex-jump", cmd, "none", { 0.3, 0.86, 0.4, 0.1 }, ahead)
  end,
}
rex.bind("ctrl+a>s", "jump_to_tab")

-- Back and forward through visited panes, across tabs and sessions (vim's jump list keys).
rex.bind("ctrl+a>o", "client.navigate.back")
rex.bind("ctrl+a>i", "client.navigate.forward")

-- Pane focus after the ctrl+a prefix: arrows and vim keys
for key, dir in pairs({ left = "left", right = "right", up = "up", down = "down", h = "left", j = "down", k = "up", l = "right" }) do
  rex.bind("ctrl+a>" .. key, "pane.focus", { direction = dir })
end

-- Resize mode (Herdr prefix+r): ctrl+a then r, then h/j/k/l or arrows resize.
-- shift+h/j/k/l resize in bigger steps, = balances splits, esc or enter leaves.
-- Tiled panes move the split border (pane.resize). A focused floating pane is
-- resized directly: left/up shrink its width/height, right/down grow them.
local function focused_floating_layer()
  local view = rex.session.view{}
  for _, w in ipairs((view and view.windows) or {}) do
    if w.window_id == view.active_window_id and w.focused_block_id then
      for _, l in ipairs(w.layers or {}) do
        if l.kind == "floating" then
          for _, b in ipairs(l.blocks or {}) do
            if b.block_id == w.focused_block_id then return l end
          end
        end
      end
    end
  end
end

rex.action{
  name  = "resize_smart",
  title = "Resize Pane or Floating Pane",
  args  = { direction = "string", big = "boolean?" },
  run   = function(ctx, args)
    local layer = focused_floating_layer()
    if layer == nil then
      rex.client.queue("pane.resize", { direction = args.direction, amount = args.big and 15 or nil })
      return
    end
    local step = args.big and 0.10 or 0.03
    local x, y, w, h = layer.bounds[1], layer.bounds[2], layer.bounds[3], layer.bounds[4]
    local d = args.direction
    if d == "right" then w = w + step
    elseif d == "left" then w = w - step
    elseif d == "down" then h = h + step
    elseif d == "up" then h = h - step end
    w = math.max(0.1, math.min(w, 1 - x))
    h = math.max(0.1, math.min(h, 1 - y))
    local _, err = rex.session.resize_layer{ layer_id = layer.layer_id, bounds = { x, y, w, h } }
    if err ~= nil then error(err, 0) end
  end,
}
rex.mode("resize", { exclusive = true })
rex.bind("ctrl+a>r", "client.mode.enter", { name = "resize" })
for key, dir in pairs({ h = "left", j = "down", k = "up", l = "right", left = "left", down = "down", up = "up", right = "right" }) do
  rex.bind("resize/" .. key, "resize_smart", { direction = dir })
end
for key, dir in pairs({ h = "left", j = "down", k = "up", l = "right" }) do
  rex.bind("resize/shift+" .. key, "resize_smart", { direction = dir, big = true })
end
rex.bind("resize/=", "pane.balance")
rex.bind("resize/esc", "client.mode.exit")
rex.bind("resize/enter", "client.mode.exit")

-- Move mode: ctrl+a then m, then h/j/k/l or arrows move a floating pane
-- (shift = bigger steps). A tiled pane swaps with its neighbour instead.
-- c centers a floating pane. esc or enter leaves the mode.
rex.action{
  name  = "move_smart",
  title = "Move Pane or Floating Pane",
  args  = { direction = "string", big = "boolean?" },
  run   = function(ctx, args)
    local layer = focused_floating_layer()
    if layer == nil then
      rex.client.queue("pane.move", { direction = args.direction })
      return
    end
    local step = args.big and 0.10 or 0.03
    local x, y, w, h = layer.bounds[1], layer.bounds[2], layer.bounds[3], layer.bounds[4]
    local d = args.direction
    if d == "right" then x = x + step
    elseif d == "left" then x = x - step
    elseif d == "down" then y = y + step
    elseif d == "up" then y = y - step end
    x = math.max(0, math.min(x, 1 - w))
    y = math.max(0, math.min(y, 1 - h))
    local _, err = rex.session.resize_layer{ layer_id = layer.layer_id, bounds = { x, y, w, h } }
    if err ~= nil then error(err, 0) end
  end,
}
rex.action{
  name  = "center_floating",
  title = "Center Floating Pane",
  run   = function(ctx, args)
    local layer = focused_floating_layer()
    if layer == nil then return end
    local w, h = layer.bounds[3], layer.bounds[4]
    local _, err = rex.session.resize_layer{ layer_id = layer.layer_id, bounds = { (1 - w) / 2, (1 - h) / 2, w, h } }
    if err ~= nil then error(err, 0) end
  end,
}
rex.mode("move", { exclusive = true })
rex.bind("ctrl+a>m", "client.mode.enter", { name = "move" })
for key, dir in pairs({ h = "left", j = "down", k = "up", l = "right", left = "left", down = "down", up = "up", right = "right" }) do
  rex.bind("move/" .. key, "move_smart", { direction = dir })
end
for key, dir in pairs({ h = "left", j = "down", k = "up", l = "right" }) do
  rex.bind("move/shift+" .. key, "move_smart", { direction = dir, big = true })
end
rex.bind("move/c", "center_floating")
rex.bind("move/esc", "client.mode.exit")
rex.bind("move/enter", "client.mode.exit")

-- Float the focused pane into a centered 80% x 80% layer (replaces the default
-- alt+cmd+enter). A pane that is already floating goes back to the layout via
-- the built-in pane.float.
rex.action{
  name  = "float_centered",
  title = "Float Pane (Centered)",
  run   = function(ctx, args)
    if focused_floating_layer() ~= nil then
      rex.client.queue("pane.float")
      return
    end
    local _, err = rex.session.float_block{ block_id = ctx.block_id, bounds = { 0.1, 0.1, 0.8, 0.8 } }
    if err ~= nil then error(err, 0) end
    rex.session.focus_block{ block_id = ctx.block_id }
  end,
}
rex.bind("alt+cmd+enter", "float_centered")

-- Mission Control: every agent in one panel (`mc_inspector`) and the Clean up screen (`mc_close`).
-- Its other actions are in the palette, without keys. All of it is loaded from the installed skill, so nothing here depends
-- on where claude-config is checked out. The panel also needs mcinspectorkeys.lua beside this file.
-- Without it, or on a Rex that cannot run it, ctrl+a t opens the mission picker instead.
do
  local home = os.getenv("HOME") or ""
  local function installed(name)
    for _, agent in ipairs({ "/.pi/agent", "/.claude" }) do -- same order as mcinspectorkeys.lua
      local scripts = home .. agent .. "/skills/mission-control/scripts"
      local f = io.open(scripts .. "/" .. name, "r")
      if f then
        f:close()
        return scripts
      end
    end
  end
  local panel = installed("mc-inspector-plugin.lua")
  local scripts = panel or installed("mc-rex.lua")
  if scripts then
    local enable = dofile(scripts .. "/mc-rex.lua")
    local opened = panel ~= nil and pcall(enable, panel, "compose")
    rex.bind("ctrl+a>t", opened and "mc_inspector" or "mc_missions")
    rex.bind("ctrl+a>shift+x", "mc_close") -- ctrl+a x closes one pane
  end
end
