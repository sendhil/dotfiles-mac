# Karabiner

**Unified** is the default [Karabiner-Elements](https://karabiner-elements.pqrs.org/) profile. Leave it selected when docking or undocking. Each device keeps its own behavior, even when used together:

- **Moonlander Mark I (12951:6505):** swap left Command and Control.
- **Built-in keyboard:** tap Caps Lock for Escape, hold it for Hyper (Command+Control+Option+Shift), and use Option+Tab for Command+Tab.
- **Both keyboards:** swap Command+Tab and Control+Tab.
- **Logitech receivers (1133:50503 and 1133:50504):** reverse the vertical wheel on both mice. Only the 50504 receiver has side buttons mapped to back and forward in Rex.

## One-time setup on each Mac

In System Settings, turn **Trackpad → Scroll & Zoom → Natural scrolling** on. Then go to **Accessibility → Pointer Control** and turn **Ignore built-in trackpad when mouse or wireless trackpad is present** off. These macOS settings are not part of the Karabiner profile.

If the wheel still scrolls in the wrong direction, check the receiver's vendor and product IDs in Karabiner-EventViewer. The wheel rule targets the pointing device, not the receiver's keyboard interface.

**ExternalKeyboard** and **BuiltInKeyboard** remain available as manual fallbacks. The old Alfred switch command leaves Unified and toggles macOS scrolling, so don't run it for normal docking.

## Git Note

Karabiner-Elements rewrites `karabiner.json` whenever you switch profiles (updating the `selected` field, reformatting, adding defaults). To prevent noisy diffs, the file is marked with `skip-worktree`:

```bash
git update-index --skip-worktree karabiner/.config/karabiner/karabiner.json
```

This tells git to ignore local changes to the file. When you want to commit an actual config change:

```bash
# Temporarily unset skip-worktree
git update-index --no-skip-worktree karabiner/.config/karabiner/karabiner.json

# Stage and commit your changes
git add karabiner/.config/karabiner/karabiner.json
git commit -m "karabiner: update config"

# Re-enable skip-worktree
git update-index --skip-worktree karabiner/.config/karabiner/karabiner.json
```
