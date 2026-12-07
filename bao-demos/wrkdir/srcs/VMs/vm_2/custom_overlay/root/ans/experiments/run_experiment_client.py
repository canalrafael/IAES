import argparse
import os
import pickle
import platform
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import torch

from muLinUCB import muLinUCB
from communication import clientCommunication
from models.vgg16 import load_vgg16
from partition_info import vgg_info
from experiments.data_logger import ExperimentLogger
from dataset_evaluator import DatasetEvaluator


SCENARIOS = {
    'baseline': None,
    'scenario_a': (500, 750),
    'scenario_b': (200, 800),
    'scenario_c': (200, 400),
}

IPC_TOOL = '/root/ipc_signal'
VM3_IPC_BASE = '0x70020000'
TRIGGER_OFFSET = 0
ACK_OFFSET = 4

DEFAULT_PROFILES = [
    '/mnt/ans/profiles/vgg16FrontEndDelay_vm2.pkl',
    'models/vgg16FrontEndDelay.pkl',
]


def parse_args():
    parser = argparse.ArgumentParser(description='ANS split inference experiment on Bao (VM2 client)')
    parser.add_argument('--scenario', default='scenario_a', choices=sorted(SCENARIOS))
    parser.add_argument('--total_frames', type=int, default=1000)
    parser.add_argument('--host', default='192.168.2.1')
    parser.add_argument('--port', type=int, default=5005)
    parser.add_argument('--weights', default='/mnt/ans/weights/vgg16-397923af.pth')
    parser.add_argument('--profile', default=None)
    parser.add_argument('--dataset_dir', default='models/dataset')
    parser.add_argument('--out_dir', default=None)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--tag', default='')
    parser.add_argument('--no_ipc', action='store_true')
    parser.add_argument('--ack_timeout', type=float, default=5.0)
    parser.add_argument('--net_retries', type=int, default=5)
    parser.add_argument('--retry_wait', type=float, default=2.0)
    parser.add_argument('--no_sync', action='store_true')
    return parser.parse_args()


def phase_bounds(scenario, total_frames):
    bounds = SCENARIOS[scenario]
    if bounds is None:
        return None
    scale = total_frames / 1000.0
    return int(round(bounds[0] * scale)), int(round(bounds[1] * scale))


def phase_of(index, bounds):
    if bounds is None or index < bounds[0]:
        return 'nominal', False
    if index < bounds[1]:
        return 'attack', True
    return 'recovery', False


def ipc_call(*args):
    env = dict(os.environ, IPC_BASE=VM3_IPC_BASE)
    proc = subprocess.run([IPC_TOOL] + [str(a) for a in args], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, timeout=5)
    return proc.stdout.strip()


def set_contention(enable, timeout):
    want = '1' if enable else '0'
    ipc_call('write', TRIGGER_OFFSET, want)
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        if ipc_call('read', ACK_OFFSET) == want:
            return True, time.perf_counter() - t0
        time.sleep(0.05)
    return False, time.perf_counter() - t0


def request(host, port, msg):
    comm = clientCommunication(host, port)
    comm.send_msg(msg)
    reply = comm.receive_msg()
    comm.close_channel()
    return reply


def offload(host, port, partition, tensor, retries, wait):
    for attempt in range(retries + 1):
        comm = clientCommunication(host, port)
        try:
            t1 = time.perf_counter()
            comm.send_msg([partition, tensor])
            reply = comm.receive_msg()
            delay = time.perf_counter() - t1
            comm.close_channel()
            res, server_compute = reply
            return res, server_compute, delay, comm.last_tx_bytes, attempt
        except Exception as exc:
            try:
                comm.close_channel()
            except Exception:
                pass
            if attempt == retries:
                raise
            print('offload failed (%r), retry %d/%d in %.0fs' % (exc, attempt + 1, retries, wait))
            time.sleep(wait)


def load_profile(path):
    candidates = [path] if path else DEFAULT_PROFILES
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            with open(candidate, 'rb') as f:
                return candidate, [float(x) for x in pickle.load(f)]
    raise FileNotFoundError('no front-end delay profile found in %s' % candidates)


def default_out_dir():
    if os.path.isdir('/mnt/ans/results'):
        return '/mnt/ans/results'
    return os.path.join('experiments', 'data')


def main():
    args = parse_args()
    use_ipc = not args.no_ipc and os.path.exists(IPC_TOOL)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.set_num_threads(1)

    server_time = request(args.host, args.port, {'type': 'TIME'})['time']
    mono0 = time.perf_counter()

    def wall():
        return server_time + (time.perf_counter() - mono0)

    run_id = '%s_%s_s%d' % (args.scenario, time.strftime('%Y%m%d_%H%M%S', time.localtime(server_time)), args.seed)
    if args.tag:
        run_id += '_' + args.tag

    model = load_vgg16(args.weights)
    profile_path, front_delay = load_profile(args.profile)
    controller = muLinUCB(mu=0.25, layerInfo=vgg_info, frontDelay=front_delay)
    last_action = len(vgg_info) - 1

    evaluator = DatasetEvaluator(dataset_dir=args.dataset_dir, auto_download=False)
    bounds = phase_bounds(args.scenario, args.total_frames)
    logger = ExperimentLogger(run_id, args.out_dir or default_out_dir())

    print('run_id=%s frames=%d scenario=%s bounds=%s ipc=%s images=%d profile=%s' % (
        run_id, args.total_frames, args.scenario, bounds, use_ipc, len(evaluator.image_files), profile_path))
    print('csv=%s' % logger.csv_path)

    meta = {
        'run_id': run_id,
        'args': vars(args),
        'use_ipc': use_ipc,
        'phase_bounds': bounds,
        'profile_path': profile_path,
        'front_delay_profile_s': front_delay,
        'python': sys.version.split()[0],
        'torch': torch.__version__,
        'numpy': np.__version__,
        'machine': platform.machine(),
        'num_images': len(evaluator.image_files),
        'force_sample_frame_initial': float(controller.forceSampleFrame),
        'start_wall': wall(),
        'transitions': [],
        'status': 'running',
    }
    logger.write_meta(meta)

    contention_req = False
    contention_ack = False
    doubling_frame = 0
    frames_done = 0

    if use_ipc:
        ok, waited = set_contention(False, args.ack_timeout)
        meta['transitions'].append({'frame': 0, 'enable': False, 'ack': ok, 'wait_s': waited, 'wall': wall()})

    try:
        with torch.inference_mode():
            for index in range(args.total_frames):
                frame = index + 1
                phase, attack = phase_of(index, bounds)

                if attack != contention_req:
                    contention_req = attack
                    if use_ipc:
                        ok, waited = set_contention(attack, args.ack_timeout)
                        contention_ack = attack if ok else (not attack)
                    else:
                        ok, waited = False, 0.0
                    meta['transitions'].append({'frame': frame, 'enable': attack, 'ack': ok,
                                                'wait_s': waited, 'wall': wall()})
                    print('[transition] frame %d -> %s (ack=%s, %.2fs)' % (frame, phase, ok, waited))

                doubling_frame += 1
                if controller.updateDoublingTrickFrameNum(doubling_frame):
                    doubling_frame = 0

                input_tensor, gt_class, img_path = evaluator.get_frame(frame)

                partition = controller.getEstimationAction(True, doubling_frame)
                forced = (doubling_frame % controller.forceSampleFrame == 0)
                est_delay = controller.last_estimates[partition]

                t0 = time.perf_counter()
                if partition == last_action:
                    res = model(input_tensor)
                    local_delay = time.perf_counter() - t0
                    offload_delay = 0.0
                    server_compute = 0.0
                    tx_bytes = 0
                    retries = 0
                else:
                    mid = model(input_tensor, server=False, partition=partition)
                    local_delay = time.perf_counter() - t0
                    res, server_compute, offload_delay, tx_bytes, retries = offload(
                        args.host, args.port, partition, mid, args.net_retries, args.retry_wait)
                    del mid

                controller.updateA_b(partition, offload_delay)

                top1_ok, top5_ok, top1_acc, _ = evaluator.update_accuracy(res, gt_class)
                pred_top1 = int(torch.argmax(res).item())

                logger.log_frame(
                    frame=frame,
                    wall_ts=wall(),
                    phase=phase,
                    contention_req=contention_req,
                    contention_ack=contention_ack,
                    partition=partition,
                    forced_sample=forced,
                    est_delay_s=est_delay,
                    front_profile_s=front_delay[partition],
                    local_delay_s=local_delay,
                    offload_delay_s=offload_delay,
                    server_compute_s=server_compute,
                    e2e_s=local_delay + offload_delay,
                    tx_bytes=tx_bytes,
                    offload_retries=retries,
                    gt_class=gt_class,
                    pred_top1=pred_top1,
                    top1_ok=top1_ok,
                    top5_ok=top5_ok,
                    image=os.path.relpath(img_path, args.dataset_dir),
                )
                frames_done = frame

                if frame == 1 or frame % 25 == 0:
                    print('[%-8s] frame %4d/%d split %2d local %7.1fms offload %7.1fms server %6.1fms top1 %.1f%%' % (
                        phase, frame, args.total_frames, partition, local_delay * 1e3,
                        offload_delay * 1e3, server_compute * 1e3, top1_acc))
        meta['status'] = 'done'
    except KeyboardInterrupt:
        meta['status'] = 'interrupted'
        print('interrupted')
    except Exception as exc:
        meta['status'] = 'error: %r' % (exc,)
        raise
    finally:
        if use_ipc:
            ok, waited = set_contention(False, args.ack_timeout)
            meta['transitions'].append({'frame': frames_done, 'enable': False, 'ack': ok,
                                        'wait_s': waited, 'wall': wall()})
        logger.close()
        meta['frames_done'] = frames_done
        meta['end_wall'] = wall()
        if evaluator.total_evaluated:
            meta['top1_acc'] = 100.0 * evaluator.top1_correct / evaluator.total_evaluated
            meta['top5_acc'] = 100.0 * evaluator.top5_correct / evaluator.total_evaluated
        logger.write_meta(meta)
        print('saved %d frames: %s' % (frames_done, logger.csv_path))
        if not args.no_sync:
            for name, content in logger.read_files().items():
                try:
                    request(args.host, args.port, {'type': 'SYNC_FILE', 'filename': name, 'content': content})
                except Exception as exc:
                    print('sync of %s failed: %r' % (name, exc))


if __name__ == '__main__':
    main()
