#!/bin/bash
# Link the Rex config and commands into the home folder, check the config and reload it.
# Safe to run again after every pull. A config that is not from this repo is left alone.
set -euo pipefail
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
cd "$(dirname "$0")/.."

command -v stow >/dev/null || { echo 'GNU Stow is required; install it with: brew install stow' >&2; exit 1; }

# Stow refuses links it would have written differently, such as ones made by hand with a full
# path. Anything that already leads to the right file needs no work.
skip=()
while IFS= read -r path; do
  if [[ "$HOME/$path" -ef "rex/$path" ]]; then skip+=("--ignore=${path//./\\.}"); fi
done < <(cd rex && printf '%s\n' .config/rex .config/rex/*.lua .local/bin/rex-*)
stow -t "$HOME" ${skip[@]+"${skip[@]}"} rex
echo 'Rex config linked.'

command -v rex >/dev/null || { echo 'The rex command was not found; the config loads when Rex first starts.'; exit 0; }
rex config check
status=0
rex config reload --autostart=false || status=$?
[[ $status -ne 4 ]] || { echo 'Rex could not be reached, so nothing was reloaded. If it is not running, the config loads when it starts.'; exit 0; }
exit "$status"
