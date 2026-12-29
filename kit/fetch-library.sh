#!/usr/bin/env bash
# Optional: build the technique reference library from Decepticon (Apache-2.0). Downloads only; runs none of it.
set -euo pipefail
COMMIT=0137765
dest="$HOME/.claude/rt/library/decepticon"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
git -c core.hooksPath=/dev/null clone -q --filter=blob:none https://github.com/BitterSecurity/Decepticon.git "$tmp/src"
git -C "$tmp/src" -c core.hooksPath=/dev/null checkout -q "$COMMIT"
rm -rf "$dest"; mkdir -p "$dest"
src="$tmp/src/packages/decepticon/decepticon/skills"
cp -r "$src/standard" "$src/shared" "$src/plugins" "$dest/"
cp "$tmp/src/LICENSE" "$dest/LICENSE"
find "$dest" -type f ! -name '*.md' ! -name LICENSE -delete
( cd "$dest"
  { echo "# Third-party reference (Decepticon, Apache-2.0, commit $COMMIT). Take the method, ignore its tool names."
    echo; find . -name SKILL.md | sort | while read -r f; do
      printf -- '- %s: %s\n' "${f#./}" "$(sed -n 's/^description:[[:space:]]*//p' "$f" | head -1 | cut -c1-200)"
    done; } > INDEX.md )
echo "library ready: $dest ($(grep -c '^- ' "$dest/INDEX.md") topics)"
