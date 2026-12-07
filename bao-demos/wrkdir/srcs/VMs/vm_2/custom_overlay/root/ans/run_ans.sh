#!/bin/sh

ANS_ROOT=${ANS_ROOT:-/mnt/ans}
IPC_SIGNAL=/root/ipc_signal

[ -f "$ANS_ROOT/autorun.conf" ] && . "$ANS_ROOT/autorun.conf"
SERVER_IP=${SERVER_IP:-192.168.2.1}
WEIGHTS=${WEIGHTS:-$ANS_ROOT/weights/vgg16-397923af.pth}
FRAMES=${FRAMES:-1000}
REPS=${REPS:-3}
SCENARIOS=${SCENARIOS:-"baseline scenario_a scenario_b scenario_c"}
TRIALS=${TRIALS:-10}
MODE=${MODE:-matrix}
TAG=${TAG:-}

cd "$ANS_ROOT/ans" || exit 1
export PYTHONPATH="$ANS_ROOT/site-packages:$ANS_ROOT/ans"
export OMP_NUM_THREADS=1
mkdir -p "$ANS_ROOT/results" "$ANS_ROOT/profiles" "$ANS_ROOT/logs"

ipc() {
    IPC_BASE=0x70020000 $IPC_SIGNAL "$@"
}

wait_ack() {
    i=0
    while [ $i -lt 50 ]; do
        [ "$(ipc read 4)" = "$1" ] && echo "ack=$1 after $((i * 100)) ms" && return 0
        i=$((i + 1))
        sleep 0.1
    done
    echo "no ack=$1 after 5 s"
    return 1
}

PROFILE="$ANS_ROOT/profiles/vgg16FrontEndDelay_vm2.pkl"

calibrate() {
    python3 profile_frontend.py --weights "$WEIGHTS" --trials "$TRIALS" --out "$PROFILE" --tag "$TAG"
}

run_one() {
    python3 experiments/run_experiment_client.py --scenario "$1" --total_frames "$2" \
        --host "$SERVER_IP" --weights "$WEIGHTS" --out_dir "$ANS_ROOT/results" --seed "${3:-0}" --tag "$TAG"
}

matrix() {
    [ -f "$PROFILE" ] || calibrate || return 1
    rep=1
    while [ $rep -le "$REPS" ]; do
        for sc in $SCENARIOS; do
            echo "=== rep $rep/$REPS scenario $sc"
            run_one "$sc" "$FRAMES" "$rep" || echo "run $sc rep $rep failed"
        done
        rep=$((rep + 1))
    done
}

case "$1" in
    check)
        python3 experiments/check_env.py --weights "$WEIGHTS"
        ;;
    ipc-test)
        ipc write 0 1 && wait_ack 1
        sleep 2
        ipc write 0 0 && wait_ack 0
        ;;
    calibrate)
        calibrate
        ;;
    run)
        run_one "${2:-scenario_a}" "${3:-$FRAMES}" "${4:-0}"
        ;;
    matrix)
        matrix
        ;;
    auto)
        case "$MODE" in
            check) python3 experiments/check_env.py --weights "$WEIGHTS" ;;
            calibrate) calibrate ;;
            run) run_one "${SCENARIO:-scenario_a}" "$FRAMES" "${SEED:-0}" ;;
            *) matrix ;;
        esac
        ;;
    *)
        echo "usage: $0 check | ipc-test | calibrate | run <scenario> [frames] [seed] | matrix | auto"
        echo "scenarios: baseline scenario_a scenario_b scenario_c"
        exit 1
        ;;
esac
