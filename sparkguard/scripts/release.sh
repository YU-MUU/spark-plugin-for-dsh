#!/usr/bin/env bash
# Build the two release artefacts and SHA256SUMS. Run from the repo root.
set -euo pipefail
VERSION="$(tr -d '[:space:]' < VERSION)"
OUT="dist/SparkGuard-$VERSION"
rm -rf dist
mkdir -p "$OUT"

# skill bundle: what a user unzips into ~/.dsh/skills/
mkdir -p "$OUT/sparkguard"
cp SKILL.md sg.py README.md LICENSE VERSION CHANGELOG.md "$OUT/sparkguard/"
cp -r examples "$OUT/sparkguard/"

# repo archive: everything tracked, without local state
git ls-files -z 2>/dev/null | xargs -0 -I{} cp --parents {} "$OUT/sparkguard-$VERSION/" 2>/dev/null || {
  mkdir -p "$OUT/sparkguard-$VERSION"
  cp -r SKILL.md sg.py README.md LICENSE VERSION CHANGELOG.md SECURITY.md \
        Makefile .gitignore .github tests examples scripts "$OUT/sparkguard-$VERSION/"
}

( cd "$OUT" && zip -qr "../SparkGuard-$VERSION-skill.zip" sparkguard && \
  zip -qr "../SparkGuard-$VERSION-repo.zip" "sparkguard-$VERSION" )
( cd dist && sha256sum "SparkGuard-$VERSION-skill.zip" "SparkGuard-$VERSION-repo.zip" \
    > SHA256SUMS )
cat dist/SHA256SUMS
