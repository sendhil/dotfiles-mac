alias darkMode="2>/dev/null defaults read -g AppleInterfaceStyle"

# Pi: enable background shell tasks only (no delegation, Fusion, or attribution).
export PI_BG_FEATURES=process

export DO_NOT_TRACK=1   # cross-tool standard
export PI_CLIPBOARD_OSC52=1   # pi: also send copies to the terminal (OSC 52) so they reach a remote Rex client
