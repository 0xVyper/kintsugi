#!/bin/sh
# Boots the Whonix Gateway and turns this network namespace into its workstation side.
# The agent container joins this namespace, so everything it sends leaves through the gateway.
set -eu
QEMU_UID=900 PROXY_UID=901
GW=10.152.152.10 ME=10.152.152.11

# Close everything before anything else runs.
iptables -P OUTPUT DROP; iptables -F OUTPUT; iptables -A OUTPUT -o lo -j ACCEPT
ip6tables -P OUTPUT DROP; ip6tables -F OUTPUT; ip6tables -A OUTPUT -o lo -j ACCEPT

DEFGW="$(ip -4 route show default | awk '{print $3; exit}')"
NET="$(ip -4 route show dev eth0 scope link | awk '{print $1; exit}')"
CONSOLE_IP="$(getent ahostsv4 "${CONSOLE_HOST:-console}" | awk '{print $1; exit}')"
[ -n "$DEFGW" ] && [ -n "$NET" ] && [ -n "$CONSOLE_IP" ] || { echo "[whonix] cannot read the container network" >&2; exit 1; }

mkdir -p /dev/net; [ -e /dev/net/tun ] || mknod /dev/net/tun c 10 200
ip tuntap add tap0 mode tap user qemu
ip addr add "$ME/18" dev tap0; ip link set tap0 up

iptables -A OUTPUT -o tap0 -j ACCEPT
iptables -A OUTPUT -o eth0 -p tcp -d "$CONSOLE_IP" --dport 8899 -j ACCEPT
iptables -A OUTPUT -o eth0 -m owner --uid-owner "$QEMU_UID" -j ACCEPT
iptables -A OUTPUT -o eth0 -m owner --uid-owner "$PROXY_UID" -p tcp --dport 443 -j ACCEPT

# qemu and the proxy keep the container's normal route; everything else goes to the gateway.
ip route add "$NET" dev eth0 table 100; ip route add default via "$DEFGW" table 100
ip route add 10.152.128.0/18 dev tap0 table 100
ip rule add uidrange "$QEMU_UID-$PROXY_UID" table 100
ip route replace default via "$GW" dev tap0

printf '%s %s\n' "$CONSOLE_IP" "${CONSOLE_HOST:-console}" >> /etc/hosts
echo "nameserver $GW" > /etc/resolv.conf

[ -r /whonix/gateway.qcow2 ] || { echo "[whonix] /whonix/gateway.qcow2 is missing, run ./kintsugi setup" >&2; exit 1; }
[ -e /state/gateway.qcow2 ] || qemu-img create -q -f qcow2 -b /whonix/gateway.qcow2 -F qcow2 /state/gateway.qcow2
chown -R qemu /state; chmod 666 /dev/kvm 2>/dev/null || true

setpriv --reuid="$PROXY_UID" --regid="$PROXY_UID" --clear-groups python3 -I /opt/proxy.py &
exec setpriv --reuid="$QEMU_UID" --regid="$QEMU_UID" --groups="$(stat -c %g /dev/kvm)" \
  qemu-system-x86_64 -machine q35,accel=kvm -cpu host -smp 1 -m "${GATEWAY_MEMORY:-1024}" \
  -display none -vga virtio \
  -drive file=/state/gateway.qcow2,if=virtio,format=qcow2 \
  -netdev user,id=ext -device virtio-net-pci,netdev=ext \
  -netdev tap,id=int,ifname=tap0,script=no,downscript=no -device virtio-net-pci,netdev=int \
  -device virtio-rng-pci \
  -serial file:/state/serial.log -monitor unix:/state/monitor.sock,server,nowait
