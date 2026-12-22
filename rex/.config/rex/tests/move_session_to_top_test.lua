-- Run: luajit rex/.config/rex/tests/move_session_to_top_test.lua
local actions, moves = {}, {}
local sessions = {
  { session_id = "session:first", label = "First" },
  { session_id = "session:second", label = "Second" },
  { session_id = "session:third", label = "Third" },
}

rex = {
  action = function(def) actions[def.name] = def end,
  bind = function() end,
  mode = function() end,
  log = function() end,
  call = function(method, args)
    if method == "session.list" then
      return { sessions = sessions }
    elseif method == "session.move" then
      moves[#moves + 1] = args
      return {}
    end
    error("unexpected server method: " .. tostring(method))
  end,
}

dofile(arg[1] or "rex/.config/rex/init.lua")

local def = actions.move_session_to_top
assert(def and def.title == "Move Session to Top", "missing Move Session to Top action")
assert(def.category == "Sessions", "expected Sessions category")

-- Moving a non-first session places it before the current first session.
local res = def.run({ session_id = "session:third" })
assert(res.moved == true, "expected moved = true")
assert(res.session_id == "session:third")
assert(res.before_session_id == "session:first")
assert(#moves == 1, "expected exactly one session.move call")
assert(moves[1].session_id == "session:third")
assert(moves[1].before_session_id == "session:first")

-- Moving a session that is already at the top is a no-op (avoids bad_request).
moves = {}
res = def.run({ session_id = "session:first" })
assert(res.moved == false, "expected moved = false when already first")
assert(#moves == 0, "must not call session.move when already at top")

-- Missing session_id raises a clear error.
local ok, err = pcall(def.run, {})
assert(not ok and tostring(err):find("Select a session", 1, true), "expected helpful error without session_id")

-- Server error from session.move is propagated.
rex.call = function(method)
  if method == "session.list" then return { sessions = sessions } end
  if method == "session.move" then return nil, "conflict: not attached" end
end
ok, err = pcall(def.run, { session_id = "session:second" })
assert(not ok and tostring(err):find("conflict", 1, true), "expected session.move error to propagate")

print("move_session_to_top tests passed")
