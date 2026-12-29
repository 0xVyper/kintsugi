#!/usr/bin/env bash
# Install the kit for Claude Code. Existing files are backed up, never overwritten silently.
#   ./kit/install.sh              agents, skills, scope guard, technique notebook, profile template
#   ./kit/install.sh --bridge     also the chat bridge as a systemd user service
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; repo="$(dirname "$here")"
c="$HOME/.claude"; stamp="$(date +%Y%m%d%H%M%S)"
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
mkdir -p "$c/agents" "$c/skills" "$c/rt/kb" "$HOME/.local/bin"

put() { # src dst
  if [ -e "$2" ] && ! cmp -s "$1" "$2"; then cp "$2" "$2.bak-$stamp"; fi
  cp "$1" "$2"
}
for f in "$here"/agents/*.md; do put "$f" "$c/agents/$(basename "$f")"; done
for d in "$here"/skills/*/; do n="$(basename "$d")"; mkdir -p "$c/skills/$n"; put "$d/SKILL.md" "$c/skills/$n/SKILL.md"; done
for f in scope_guard.py rt-scope NOTICE.md; do put "$here/rt/$f" "$c/rt/$f"; done
for f in kb.py seed.jsonl; do put "$here/rt/kb/$f" "$c/rt/kb/$f"; done
chmod +x "$c/rt/rt-scope" "$c/rt/kb/kb.py"
ln -sfn "$c/rt/rt-scope" "$HOME/.local/bin/rt-scope"
ln -sfn "$c/rt/kb/kb.py" "$HOME/.local/bin/rtkb"
[ -e "$c/rt/profile.md" ] || cp "$here/profile.example.md" "$c/rt/profile.md"
[ -e "$c/rt/kb/blocklist.txt" ] || echo "# one term per line: employer, client, product names the notebook must refuse" > "$c/rt/kb/blocklist.txt"
python3 -I "$c/rt/kb/kb.py" import "$c/rt/kb/seed.jsonl" >/dev/null

python3 -I - "$c/settings.json" "$stamp" <<'PY'
import json, os, shutil, sys
p, stamp = sys.argv[1], sys.argv[2]
d = json.load(open(p)) if os.path.exists(p) else {}
cmd = "python3 -I ~/.claude/rt/scope_guard.py"
hooks = d.setdefault("hooks", {}).setdefault("PreToolUse", [])
if not any(cmd in json.dumps(h) for h in hooks):
    if os.path.exists(p):
        shutil.copy(p, p + ".bak-" + stamp)
    hooks.append({"matcher": "Bash", "hooks": [{"type": "command", "command": cmd, "timeout": 5}]})
    json.dump(d, open(p, "w"), indent=2, ensure_ascii=False)
    print("scope guard hook added to settings.json")
PY

if [ "${1:-}" = "--bridge" ]; then
  mkdir -p "$HOME/.config/systemd/user"
  sed "s#%h/artex-console/chat_bridge.py#$repo/chat_bridge.py#" "$repo/examples/artex-chat-bridge.service" > "$HOME/.config/systemd/user/artex-chat-bridge.service"
  systemctl --user daemon-reload && systemctl --user enable --now artex-chat-bridge
fi

cat <<MSG

Installed. Next:
  1. Fill in your profile:        $c/rt/profile.md
  2. Block your employer/client:  $c/rt/kb/blocklist.txt
  3. Console:                     cd $repo && cp .env.example .env && docker compose up -d
     (export KINTSUGI_DIR=$repo if it is not ~/kintsugi)
  4. Optional reference library:  $here/fetch-library.sh
  5. In Claude Code, say:         "read my profile and start an engagement"
MSG
