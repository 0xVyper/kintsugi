#!/bin/sh
set -eu
# baseline (plumbing, hook de escopo, symlinks, seed): instala os stubs publicos do kit
/opt/kintsugi/kit/install.sh >/dev/null 2>&1 || true
c="$HOME/.claude"; mkdir -p "$c/agents" "$c/skills" "$c/rt"
# integracao REAL do host, montada read-only, vence o stub
[ -d /opt/host-agents ] && cp -f /opt/host-agents/*.md "$c/agents/" 2>/dev/null || true
if [ -d /opt/host-skills ]; then
  for d in /opt/host-skills/*/; do n="$(basename "$d")"; rm -rf "$c/skills/$n"; cp -rL "$d" "$c/skills/$n" 2>/dev/null || true; done
fi
[ -d /opt/host-rt ] && cp -rL /opt/host-rt/. "$c/rt/" 2>/dev/null || true
chmod +x "$c/rt/rt-scope" "$c/rt/kb/kb.py" 2>/dev/null || true
ln -sfn "$c/rt/kb/kb.py" "$HOME/.local/bin/rtkb" 2>/dev/null || true
ln -sfn "$c/rt/rt-scope" "$HOME/.local/bin/rt-scope" 2>/dev/null || true
# carrega o escopo se o roe.json estiver preenchido (senao o guard fica inerte, de proposito)
if [ -s /opt/roe.json ] && ! grep -q '<PREENCHA' /opt/roe.json; then
  "$c/rt/rt-scope" file /opt/roe.json 2>&1 | sed 's/^/[scope] /' || true
else
  echo "[scope] roe.json nao preenchido: guard inerte ate voce preencher e recarregar"
fi
echo "[sandbox] egress $(python3 -I /opt/kintsugi/netguard.py 2>&1 || true)"
exec python3 -I /opt/kintsugi/chat_bridge.py
