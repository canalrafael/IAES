#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ANS_SRC="$REPO_ROOT/bao-demos/wrkdir/srcs/VMs/vm_2/custom_overlay/root/ans"

ANS_NFS_DIR="${ANS_NFS_DIR:-/srv/ans_nfs}"
ANS_BIND="${ANS_BIND:-192.168.2.1}"
ANS_PORT="${ANS_PORT:-5005}"
ANS_PY="${ANS_PY:-python3}"
ANS_IFACE="${ANS_IFACE:-}"
WEIGHTS="$ANS_NFS_DIR/weights/vgg16-397923af.pth"

if ! ip -4 -o addr show | grep -q " $ANS_BIND/"; then
    echo "[ans_server] $ANS_BIND is not configured on any interface."
    echo "  wired interfaces:"
    ip -br link | awk '$1 ~ /^(en|eth)/ {print "    " $1}'
    echo "  set it with (replace IFACE):"
    echo "    nmcli con add type ethernet ifname ${ANS_IFACE:-IFACE} con-name ans-pi ipv4.method manual ipv4.addresses $ANS_BIND/24 ipv6.method ignore"
    echo "    nmcli con up ans-pi"
    exit 1
fi

if ! $ANS_PY -c "import torch, torchvision" 2> /dev/null; then
    echo "[ans_server] $ANS_PY has no torch. Create the server env with the same version as the Pi:"
    echo "    conda create -y -n ans_server python=3.10"
    echo "    conda run -n ans_server pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cpu"
    echo "    ANS_PY=\$HOME/miniconda3/envs/ans_server/bin/python $0"
    exit 1
fi

if [ ! -s "$WEIGHTS" ]; then
    echo "[ans_server] missing $WEIGHTS, run scripts/ans_pc_setup.sh first"
    exit 1
fi

mkdir -p "$REPO_ROOT/data/ans"
cd "$ANS_SRC"
exec $ANS_PY -u server_main.py --bind "$ANS_BIND" --port "$ANS_PORT" \
    --weights "$WEIGHTS" --out_dir "$REPO_ROOT/data/ans" "$@"
