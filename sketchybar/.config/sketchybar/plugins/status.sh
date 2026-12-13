#!/bin/bash
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
case "$1" in
  clock)
    sketchybar --set mocha.clock label="$(date '+%a %d %b  %-I:%M %p')"
    ;;
  battery)
    batt="$(pmset -g batt)"
    percent="$(printf '%s' "$batt" | sed -nE 's/.*[[:space:]]([0-9]+)%;.*/\1/p')"
    if [ -z "$percent" ]; then
      sketchybar --set mocha.battery drawing=off
      exit 0
    fi
    color=0xffa6e3a1
    icon=
    if [ "$percent" -lt 80 ]; then icon=; fi
    if [ "$percent" -lt 50 ]; then icon=; fi
    if [ "$percent" -lt 25 ]; then icon=; color=0xfff9e2af; fi
    if [ "$percent" -le 15 ]; then icon=; color=0xfff38ba8; fi
    if [[ "$batt" == *"AC Power"* ]]; then icon=; fi
    sketchybar --set mocha.battery drawing=on icon="$icon" icon.color="$color" label="$percent%"
    ;;
  volume)
    if [ "$SENDER" = mouse.exited.global ]; then
      sketchybar --set mocha.volume popup.drawing=off
      exit 0
    fi
    if [ "$SENDER" = mouse.scrolled ]; then
      "$(dirname "$0")/action.sh" scroll
      exit 0
    fi
    vol_info="$(osascript -e 'get {output volume, output muted} of (get volume settings)' 2>/dev/null)"
    volume="${vol_info%%, *}"
    muted="${vol_info##*, }"
    [[ "$volume" =~ ^[0-9]+$ ]] || exit 0
    icon=󰕾
    if [ "$muted" = true ] || [ "$volume" = 0 ]; then icon=󰖁; fi
    sketchybar --set mocha.volume icon="$icon" label="$volume%" \
      --set mocha.volume.slider slider.percentage="$volume"
    ;;
  network)
    if scutil --nwi | /usr/bin/grep -q 'Network interfaces:'; then
      sketchybar --set mocha.network icon=󰖩 icon.color=0xff94e2d5
    else
      sketchybar --set mocha.network icon=󰖪 icon.color=0xfff38ba8
    fi
    ;;
  disk)
    target="/System/Volumes/Data"
    [ -d "$target" ] || target="/"
    disk_info="$(df -Pk "$target" | awk 'NR==2 {
      avail_kb = $4 + 0;
      cap = $5; gsub(/%/, "", cap); cap += 0;
      bytes = avail_kb * 1024;
      if (bytes >= 999500000000) label = sprintf("%.1f TB", bytes / 1000000000000);
      else if (bytes >= 999500000) label = sprintf("%.0f GB", bytes / 1000000000);
      else label = sprintf("%.0f MB", bytes / 1000000);
      color = "0xff74c7ec";
      if (avail_kb < 48828125 || cap >= 85) color = "0xfff9e2af";
      if (avail_kb < 19531250 || cap >= 95) color = "0xfff38ba8";
      printf "%s\t%s\n", color, label;
    }')"
    [ -n "$disk_info" ] || exit 0
    color="${disk_info%%$'\t'*}"
    label="${disk_info#*$'\t'}"
    sketchybar --set mocha.disk icon.color="$color" label="$label"
    ;;
  front)
    if [ "$SENDER" = front_app_switched ] && [ -n "$INFO" ]; then
      sketchybar --set mocha.front label="$INFO"
    fi
    ;;
esac
