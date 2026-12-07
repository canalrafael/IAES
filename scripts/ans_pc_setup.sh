#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
ANS_SRC="$REPO_ROOT/bao-demos/wrkdir/srcs/VMs/vm_2/custom_overlay/root/ans"

ANS_NFS_DIR="${ANS_NFS_DIR:-/srv/ans_nfs}"
ANS_SUBNET="${ANS_SUBNET:-192.168.2.0/24}"
ANS_PIP="${ANS_PIP:-python3 -m pip}"
TORCH_VERSION="${TORCH_VERSION:-2.5.1}"
TORCHVISION_VERSION="${TORCHVISION_VERSION:-0.20.1}"
NUMPY_VERSION="${NUMPY_VERSION:-1.26.4}"
WEIGHTS_NAME="vgg16-397923af.pth"
WEIGHTS_URL="https://download.pytorch.org/models/$WEIGHTS_NAME"
WEIGHTS_CACHE="$HOME/.cache/torch/hub/checkpoints/$WEIGHTS_NAME"

info() { echo "[ans_pc_setup] $*"; }

usage() {
    echo "usage: $0 [--sync] [--no-nfs]"
    echo "  --sync    only re-sync the ANS code and dataset into $ANS_NFS_DIR/ans"
    echo "  --no-nfs  do everything except editing /etc/exports"
    echo "env: ANS_NFS_DIR ($ANS_NFS_DIR) ANS_SUBNET ($ANS_SUBNET) ANS_PIP ($ANS_PIP)"
}

SYNC_ONLY=0
DO_NFS=1
for arg in "$@"; do
    case "$arg" in
        --sync) SYNC_ONLY=1 ;;
        --no-nfs) DO_NFS=0 ;;
        -h|--help) usage; exit 0 ;;
        *) usage; exit 1 ;;
    esac
done

sync_code() {
    local n
    n=$(find "$ANS_SRC/models/dataset" -type f 2>/dev/null | wc -l)
    if [ "$n" -lt 1000 ]; then
        info "dataset has $n images, running unpack_dataset.sh"
        "$SCRIPT_DIR/unpack_dataset.sh"
    fi
    mkdir -p "$ANS_NFS_DIR/ans"
    rsync -a --delete --exclude __pycache__ --exclude 'experiments/data/' "$ANS_SRC/" "$ANS_NFS_DIR/ans/"
    info "code + dataset synced to $ANS_NFS_DIR/ans"
}

if [ ! -d "$ANS_NFS_DIR" ]; then
    info "creating $ANS_NFS_DIR (sudo)"
    sudo mkdir -p "$ANS_NFS_DIR"
    sudo chown "$(id -u):$(id -g)" "$ANS_NFS_DIR"
fi

if [ "$SYNC_ONLY" = "1" ]; then
    sync_code
    exit 0
fi

mkdir -p "$ANS_NFS_DIR"/{site-packages,weights,results,logs,profiles}
sync_code

if [ ! -d "$ANS_NFS_DIR/site-packages/torch" ]; then
    info "installing aarch64 cp310 wheels into $ANS_NFS_DIR/site-packages"
    PIP_TARGET_ARGS=(--no-compile --upgrade --target "$ANS_NFS_DIR/site-packages"
        --platform manylinux2014_aarch64 --platform manylinux_2_17_aarch64
        --platform manylinux_2_28_aarch64 --platform linux_aarch64
        --python-version 3.10 --implementation cp --abi cp310 --only-binary=:all:)
    $ANS_PIP install "${PIP_TARGET_ARGS[@]}" --no-deps \
        "torch==$TORCH_VERSION" "torchvision==$TORCHVISION_VERSION"
    $ANS_PIP install "${PIP_TARGET_ARGS[@]}" \
        "numpy==$NUMPY_VERSION" pillow filelock typing-extensions "sympy==1.13.1" networkx jinja2 fsspec
else
    info "site-packages/torch already present, skipping wheels"
fi

if [ ! -s "$ANS_NFS_DIR/weights/$WEIGHTS_NAME" ]; then
    if [ -s "$WEIGHTS_CACHE" ]; then
        info "copying weights from $WEIGHTS_CACHE"
        cp "$WEIGHTS_CACHE" "$ANS_NFS_DIR/weights/$WEIGHTS_NAME"
    else
        info "downloading $WEIGHTS_URL"
        curl -L --fail -o "$ANS_NFS_DIR/weights/$WEIGHTS_NAME.part" "$WEIGHTS_URL"
        mv "$ANS_NFS_DIR/weights/$WEIGHTS_NAME.part" "$ANS_NFS_DIR/weights/$WEIGHTS_NAME"
    fi
fi

if [ ! -f "$ANS_NFS_DIR/autorun.conf" ]; then
    cat > "$ANS_NFS_DIR/autorun.conf" <<'EOF'
AUTORUN=0
MODE=matrix
SCENARIOS="baseline scenario_a scenario_b scenario_c"
REPS=3
FRAMES=1000
TRIALS=10
SERVER_IP=192.168.2.1
EOF
    info "wrote $ANS_NFS_DIR/autorun.conf (AUTORUN=0)"
fi

if [ "$DO_NFS" = "1" ]; then
    if ! command -v exportfs > /dev/null; then
        info "exportfs not found: sudo apt install nfs-kernel-server, then re-run this script"
        exit 1
    fi
    EXPORT_LINE="$ANS_NFS_DIR $ANS_SUBNET(rw,sync,no_subtree_check,all_squash,anonuid=$(id -u),anongid=$(id -g))"
    if ! grep -qsF "$ANS_NFS_DIR $ANS_SUBNET(" /etc/exports; then
        info "adding to /etc/exports (sudo): $EXPORT_LINE"
        echo "$EXPORT_LINE" | sudo tee -a /etc/exports > /dev/null
    fi
    sudo exportfs -ra
    info "NFS exports:"
    sudo exportfs -v | grep -F "$ANS_NFS_DIR" || true
fi

info "done. layout:"
du -sh "$ANS_NFS_DIR"/* 2>/dev/null || true
