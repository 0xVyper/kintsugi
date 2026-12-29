FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends qemu-system-x86 qemu-utils iproute2 iptables python3 curl ca-certificates socat \
 && rm -rf /var/lib/apt/lists/* && useradd -u 900 -M qemu && useradd -u 901 -M proxy2
COPY entrypoint.sh entrypoint-socks.sh proxy.py /opt/
ENTRYPOINT ["/opt/entrypoint.sh"]
