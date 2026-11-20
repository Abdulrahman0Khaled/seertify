#!/usr/bin/env bash
# يُحدّث دليل البرامج العربي (XMLTV) لقنوات MBC عبر ساحب iptv-org.
set -euo pipefail

WORK=/tmp/epg-work
REPO=/tmp/epg-repo
OUT=/opt/media-stack/data/media/epg.xml
LOG=/home/ubuntu/ai-job-search/ops/flixy_epg_refresh.log

mkdir -p "$WORK"

if [ ! -d "$REPO/node_modules" ]; then
  echo "$(date -Is) repo missing — cloning" >> "$LOG"
  rm -rf "$REPO"
  git clone --depth 1 -q https://github.com/iptv-org/epg.git "$REPO"
  (cd "$REPO" && npm install --ignore-scripts --no-audit --no-fund >/dev/null 2>&1)
fi

/usr/bin/python3 /home/ubuntu/ai-job-search/ops/flixy_epg_map.py "$REPO" "$WORK/channels.xml" >> "$LOG" 2>&1

export PUPPETEER_EXECUTABLE_PATH="$HOME/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome"
cd "$REPO"
npm run grab -- --channels "$WORK/channels.xml" --days 3 -o "$WORK/guide.xml" >> "$LOG" 2>&1

cp "$WORK/guide.xml" "$OUT"
chmod 644 "$OUT"
echo "$(date -Is) guide updated: $(grep -c '<programme' "$OUT") programmes" >> "$LOG"
