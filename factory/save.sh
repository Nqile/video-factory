#!/bin/bash
# Save each finished video to its own branch, replacing the last take, so the repo stays small.
set -e
for d in ${1:-out/*/}; do
  n=$(basename "$d"); t=$(mktemp -d); cp -r "$d". "$t"/
  cat "$t/report.md" >> "${GITHUB_STEP_SUMMARY:-/dev/null}" || true
  git -C "$t" init -q -b "video/$n"
  git -C "$t" config user.name "video-factory"; git -C "$t" config user.email "actions@github.com"
  git -C "$t" add -A && git -C "$t" commit -qm "Video: $n"
  git -C "$t" push -qf "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git" "video/$n"
done
