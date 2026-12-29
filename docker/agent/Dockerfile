FROM node:22-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 curl ca-certificates git jq dnsutils nmap procps xz-utils \
 && rm -rf /var/lib/apt/lists/* && npm install -g @anthropic-ai/claude-code && npm cache clean --force
COPY . /opt/kintsugi
RUN printf 'unset HTTPS_PROXY https_proxy\n' > /opt/noproxy.sh && install -d -o node -g node /home/node/work /nix
USER node
ENV USER=node
# single-user nix (no root, no sandbox): agents fetch their own tools, through Tor when the lock is on
RUN mkdir -p ~/.config/nix && printf 'experimental-features = nix-command flakes\nsandbox = false\nfilter-syscalls = false\n' > ~/.config/nix/nix.conf \
 && curl -fsSL https://nixos.org/nix/install | sh -s -- --no-daemon --no-modify-profile
ENV PATH=/home/node/.nix-profile/bin:$PATH NIX_SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
# technique reference library (Apache-2.0, markdown only)
RUN /opt/kintsugi/kit/fetch-library.sh
WORKDIR /home/node/work
CMD ["sh", "-c", "/opt/kintsugi/kit/install.sh >/dev/null && mkdir -p ~/.claude/skills && for d in /opt/host-skills/*/; do [ -d \"$d\" ] && [ ! -e ~/.claude/skills/$(basename $d) ] && ln -s \"$d\" ~/.claude/skills/$(basename $d); done; exec python3 -I /opt/kintsugi/chat_bridge.py"]
