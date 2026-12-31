#!/bin/bash
# Save each finished video to its own branch, replacing the last take, so the repo stays small.
set -e
for d in ${1:-out/*/}; do
  n=$(basename "$d"); t=$(mktemp -d); cp -r "$d". "$t"/
  url="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
  if ! ls "$t"/*.mp4 &>/dev/null && git clone -q --depth 1 -b "video/$n" "$url" "$t.old" &>/dev/null && ls "$t.old"/*.mp4 &>/dev/null; then
    cp "$t.old"/*.mp4 "$t"/ && cp "$t.old/stills.jpg" "$t"/ || true        # nothing new was filmed, so keep the last good video
    echo "- No new video this time. The one here is the last good take." >> "$t/report.md"
  fi
  cat "$t/report.md" >> "${GITHUB_STEP_SUMMARY:-/dev/null}" || true
  git -C "$t" init -q -b "video/$n"
  git -C "$t" config user.name "video-factory"; git -C "$t" config user.email "actions@github.com"
  git -C "$t" add -A && git -C "$t" commit -qm "Video: $n"
  git -C "$t" push -qf "$url" "video/$n"
done
