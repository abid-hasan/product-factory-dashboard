#!/usr/bin/env bash
# Copy the latest released Product Factory and Idea Lab skills into pfdash/skills/.
# Run from the repository root after a new skill release, then test and commit.
#
#   tools/sync_skills.sh [path to product-factory repo] [path to idea-lab repo]
#
# Each skill is taken from its newest git tag (git archive), never from uncommitted work.
set -euo pipefail

PF_REPO="${1:-$HOME/workspace/product-factory}"
IL_REPO="${2:-$HOME/workspace/idea-lab}"
DEST="pfdash/skills"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

[ -f pyproject.toml ] && [ -d pfdash ] || { echo "run this from the product-factory-dashboard folder"; exit 1; }

entry() {
  local name="$1" repo="$2" tag commit
  tag="$(git -C "$repo" describe --tags --abbrev=0)"
  commit="$(git -C "$repo" rev-parse --short "$tag^{commit}")"
  git -C "$repo" archive "$tag" "skills/$name" LICENSE | tar -x -C "$TMP"
  rm -rf "${DEST:?}/$name"
  mkdir -p "$DEST/$name"
  cp -R "$TMP/skills/$name/." "$DEST/$name/"
  cp "$TMP/LICENSE" "$DEST/$name/LICENSE"
  rm -rf "$TMP/skills" "$TMP/LICENSE"
  echo "  \"$name\": {\"version\": \"$tag\", \"commit\": \"$commit\", \"repo\": \"$(git -C "$repo" remote get-url origin | sed 's/\.git$//')\"}"
  echo "$name $tag ($commit)" >&2
}

{
  echo "{"
  entry product-factory "$PF_REPO"
  echo ","
  entry idea-lab "$IL_REPO"
  echo "}"
} > "$TMP/versions.json"
python3 -c "import json,sys; json.dump(json.load(open(sys.argv[1])), open(sys.argv[2],'w'), indent=2)" "$TMP/versions.json" "$DEST/VERSIONS.json"
echo "Updated $DEST. Check git diff, run a demo project, then commit."
