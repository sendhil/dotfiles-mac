-- The Mission Control panel that init.lua turns on. Rex needs a panel's module beside init.lua;
-- everything else comes from the installed skill.
local home = os.getenv("HOME") or ""
for _, agent in ipairs({ "/.pi/agent", "/.claude" }) do -- same order as init.lua
  local scripts = home .. agent .. "/skills/mission-control/scripts"
  local load = loadfile(scripts .. "/mc-inspector-plugin.lua")
  if load then return load(scripts) end
end
error("The Mission Control skill is not installed. Run setup.sh in claude-config.")
