#!/usr/bin/env bash
# Publish gex-lab/web to GitHub Pages (public repo MarcusChen1029/gex-lab, page files only).
# Usage: bash gex-lab/publish-page.sh "commit message"
set -euo pipefail
REPO="MarcusChen1029/gex-lab"
SRC="$(cd "$(dirname "$0")/web" && pwd)"
MSG="${1:-Update GEX Lab page}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if gh repo view "$REPO" >/dev/null 2>&1; then
  gh repo clone "$REPO" "$WORK" -- --quiet
else
  gh repo create "$REPO" --public --description "GEX Lab: options gamma-exposure levels and paper bots (static dashboard)"
  git -C "$WORK" init --quiet -b main
  git -C "$WORK" remote add origin "https://github.com/$REPO.git"
fi

# Replace the page files (never the _shots screenshots).
find "$WORK" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp "$SRC/index.html" "$SRC/style.css" "$SRC/app.js" "$WORK/"
touch "$WORK/.nojekyll"
# Browsers keep Pages files for 10 minutes: stamp a version on the asset links so a publish shows at once.
V="$(date -u +%Y%m%d%H%M%S)"
sed -i -e "s|href=\"style.css\"|href=\"style.css?v=$V\"|" -e "s|src=\"app.js\"|src=\"app.js?v=$V\"|" "$WORK/index.html"
grep -q "app.js?v=$V" "$WORK/index.html" || { echo "version stamp failed"; exit 1; }

git -C "$WORK" add -A
if git -C "$WORK" diff --cached --quiet; then echo "No changes to publish."; exit 0; fi
git -C "$WORK" commit --quiet -m "$MSG" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git -C "$WORK" push --quiet -u origin main

# Turn on Pages the first time (ignore the error if it is already on).
gh api -X POST "repos/$REPO/pages" -f "source[branch]=main" -f "source[path]=/" >/dev/null 2>&1 || true
echo "Published: https://marcuschen1029.github.io/gex-lab/"
