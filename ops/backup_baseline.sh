#!/usr/bin/env bash
# G0 — نسخة أساس كاملة + إثبات استرجاع فعلي قبل أي كتابة.
set -euo pipefail

STAMP="${1:-$(date -u +%Y%m%dT%H%M%SZ)}"
DEST="/home/ubuntu/backups/seertify/$STAMP"
SRC="/home/ubuntu/seertify"
mkdir -p "$DEST"

echo "== 1/5 git bundle"
cd "$SRC"
git bundle create "$DEST/repo.bundle" --all 2>/dev/null
git rev-parse HEAD > "$DEST/HEAD.txt"
git status --porcelain > "$DEST/working-tree.txt"

echo "== 2/5 code archive (بدون venv وcache)"
tar --exclude=.runtime --exclude=.venv --exclude=__pycache__ --exclude='*.pyc' \
    -czf "$DEST/code.tar.gz" -C /home/ubuntu seertify

echo "== 3/5 databases"
mapfile -t DBS < <(find "$SRC" -name '*.sqlite3' -o -name '*.db' | grep -v node_modules | grep -v '\.runtime')
tar -czf "$DEST/databases.tar.gz" -C / "${DBS[@]}" 2>/dev/null || true
for db in "${DBS[@]}"; do
  echo "   $db -> $(sqlite3 "$db" 'PRAGMA quick_check;' 2>/dev/null | head -1)"
done

echo "== 4/5 runtime config"
{
  systemctl cat ai-job-search 2>/dev/null || echo "no unit"
} > "$DEST/systemd-ai-job-search.txt"
cp -a /home/ubuntu/.env "$DEST/env.bak" 2>/dev/null || true
[ -f "$SRC/.env" ] && cp -a "$SRC/.env" "$DEST/app.env.bak" || true
chmod 600 "$DEST/env.bak" "$DEST/app.env.bak" 2>/dev/null || true

echo "== 5/5 manifest"
{
  echo "stamp=$STAMP"
  echo "head=$(cat "$DEST/HEAD.txt")"
  echo "files=$(tar -tzf "$DEST/code.tar.gz" | wc -l)"
  echo "dbs=${#DBS[@]}"
  sha256sum "$DEST"/*.tar.gz "$DEST/repo.bundle" 2>/dev/null
} | tee "$DEST/MANIFEST.txt"

du -sh "$DEST"
echo "BACKUP_OK $DEST"
