#!/usr/bin/env bash
# Boot the live ISO with SeaBIOS (legacy firmware) and verify the Limine BIOS
# stage and the usual Cosmalia checks. Complements ./test.sh, which uses OVMF.
set -euo pipefail

ISO_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
RESULT="${TEST_RESULT_DIR:-$ISO_DIR/test-results/bios}"
SRC_DIR="${SESSION_SRC_DIR:-$HOME/Code/cosmalia-session-dinit}"
ISO="$(find "$SRC_DIR/iso/out" "$ISO_DIR/out" -maxdepth 1 -name '*.iso' \
    -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | cut -d' ' -f2-)"
[[ -n "$ISO" ]] || { echo "No ISO found; run ./build.sh first" >&2; exit 1; }

mkdir -p "$RESULT"
rm -f "$RESULT/monitor.sock" "$RESULT/qmp.sock" "$RESULT/qga.sock" \
      "$RESULT/serial.sock" "$RESULT/qemu.pid" "$RESULT/report.txt"

echo "==> Booting $ISO with SeaBIOS (Limine BIOS stage)"
echo "==> Results in $RESULT"

qemu-system-x86_64 \
  -name cosmalia-artix-live-bios-test \
  -enable-kvm -cpu host -m "${QEMU_RAM:-4096}" -smp 4 \
  -cdrom "$ISO" -boot order=d \
  -vga qxl -display none -vnc 127.0.0.1:10 \
  -monitor "unix:$RESULT/monitor.sock,server,nowait" \
  -qmp "unix:$RESULT/qmp.sock,server,nowait" \
  -serial "unix:$RESULT/serial.sock,server,nowait" \
  -netdev user,id=n0,net=10.0.2.0/24,host=10.0.2.2,dns=10.0.2.3 \
  -device virtio-net-pci,netdev=n0 \
  -device virtio-keyboard-pci -device virtio-mouse-pci \
  -pidfile "$RESULT/qemu.pid" &

QPID=$!
trap 'kill "$QPID" 2>/dev/null || true' EXIT

python3 "$ISO_DIR/qemu-probe.py" "$RESULT"
echo
echo "==> BIOS boot test finished. Report:"
cat "$RESULT/report.txt"
