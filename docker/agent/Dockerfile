FROM node:22-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 curl ca-certificates git jq dnsutils nmap procps \
 && rm -rf /var/lib/apt/lists/* && npm install -g @anthropic-ai/claude-code && npm cache clean --force
COPY . /opt/kintsugi
RUN printf 'unset HTTPS_PROXY https_proxy\n' > /opt/noproxy.sh && install -d -o node -g node /home/node/work
USER node
WORKDIR /home/node/work
CMD ["sh", "-c", "/opt/kintsugi/kit/install.sh >/dev/null && exec python3 -I /opt/kintsugi/chat_bridge.py"]
