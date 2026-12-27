-- Run: luajit rex/.config/rex/tests/mission_control_panel_test.lua
-- ctrl+a t opens the panel wherever the skill has one, and the mission picker everywhere else.
local config = arg[1] or "rex/.config/rex"
local home = os.tmpname()
os.remove(home)
local function sh(command) assert(os.execute(command) ~= false, command) end
local function write(path, text)
  sh("mkdir -p '" .. path:match("^(.*)/") .. "'")
  local f = assert(io.open(path, "w"))
  f:write(text)
  f:close()
end
local real = os.getenv
os.getenv = function(name) if name == "HOME" then return home end return real(name) end

local function skill(agent) return home .. "/" .. agent .. "/skills/mission-control/scripts" end
local MC = "made = '%s'\nreturn function(scripts, mode) enabled = scripts .. ' ' .. mode; %s end\n"
local function install(agent, panel, body)
  write(skill(agent) .. "/mc-rex.lua", MC:format(agent, body or ""))
  if panel then write(skill(agent) .. "/mc-inspector-plugin.lua", "return ... .. ' ran'\n") end
end
local function clear() sh("rm -r '" .. home .. "'"); sh("mkdir '" .. home .. "'") end

local function load()
  local binds = {}
  made, enabled = nil, nil
  rex = { action = function() end, mode = function() end, log = function() end,
    bind = function(key, action) binds[key] = action end }
  dofile(config .. "/init.lua")
  return binds
end

sh("mkdir '" .. home .. "'")
-- No skill: no Mission Control keys, and the rest of the config still loads.
local binds = load()
assert(binds["ctrl+a>t"] == nil and binds["ctrl+a>g"] == nil)
assert(not pcall(dofile, config .. "/mcinspectorkeys.lua"))

-- An older skill has no panel.
install(".claude", false)
binds = load()
assert(binds["ctrl+a>t"] == "mc_missions" and binds["ctrl+a>g"] == "mc_triage" and binds["ctrl+a>d"] == "mc_record")
assert(enabled == nil)

-- Either agent's skill is enough, and both files choose the same one.
for _, agents in ipairs({ { ".claude" }, { ".pi/agent" }, { ".pi/agent", ".claude" } }) do
  clear()
  for _, agent in ipairs(agents) do install(agent, true) end
  binds = load()
  assert(binds["ctrl+a>t"] == "mc_inspector" and binds["ctrl+a>g"] == "mc_triage")
  assert(made == agents[1] and enabled == skill(agents[1]) .. " compose", enabled)
  assert(dofile(config .. "/mcinspectorkeys.lua") == skill(agents[1]) .. " ran")
end

-- Pi's copy is older than Claude's: use the one with the panel, never half of each.
clear()
install(".pi/agent", false)
install(".claude", true)
binds = load()
assert(made == ".claude" and binds["ctrl+a>t"] == "mc_inspector")
assert(dofile(config .. "/mcinspectorkeys.lua") == skill(".claude") .. " ran")

-- A panel that cannot start does not take the config down with it.
clear()
install(".pi/agent", true, "error('no')")
binds = load()
assert(binds["ctrl+a>t"] == "mc_missions" and binds["ctrl+a>d"] == "mc_record")

sh("rm -r '" .. home .. "'")
print("mission_control_panel tests passed")
