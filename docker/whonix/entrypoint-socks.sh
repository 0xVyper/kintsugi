#!/bin/sh
# Boot the Whonix gateway and forward its Tor SOCKS to the published port, so a host process can use it.
set -eu
GW=10.152.152.10 ME=10.152.152.11
mkdir -p /dev/net; [ -e /dev/net/tun ] || mknod /dev/net/tun c 10 200
ip tuntap add tap0 mode tap user qemu
ip addr add "$ME/18" dev tap0; ip link set tap0 up
chmod 666 /dev/kvm 2>/dev/null || true
[ -r /whonix/gateway.qcow2 ] || { echo "[whonix] /whonix/gateway.qcow2 missing, run ./kintsugi setup" >&2; exit 1; }
[ -e /state/gateway.qcow2 ] || qemu-img create -q -f qcow2 -b /whonix/gateway.qcow2 -F qcow2 /state/gateway.qcow2
chown -R qemu /state
setpriv --reuid=qemu --regid=qemu --groups="$(stat -c %g /dev/kvm)" \
  qemu-system-x86_64 -machine q35,accel=kvm -cpu host -smp 1 -m "${GATEWAY_MEMORY:-1024}" \
  -display none -vga virtio \
  -drive file=/state/gateway.qcow2,if=virtio,format=qcow2 \
  -netdev user,id=ext -device virtio-net-pci,netdev=ext \
  -netdev tap,id=int,ifname=tap0,script=no,downscript=no -device virtio-net-pci,netdev=int \
  -device virtio-rng-pci -serial file:/state/serial.log &
QEMU=$!
# forward every connection on :9050 to the gateway's Tor SocksPort
socat TCP-LISTEN:9050,fork,reuseaddr,bind=0.0.0.0 TCP:"$GW":9050 &
echo "[whonix] gateway booting; Tor SOCKS will be published on :9050" >&2
wait "$QEMU"   # if the VM dies, exit so the restart policy brings it back
