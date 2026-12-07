#!/usr/bin/env python3
import argparse
import os
import pickle
import socket
import time

import torch

from communication import recv_msg, send_msg
from models.vgg16 import load_vgg16


def parse_args():
    parser = argparse.ArgumentParser(description='ANS edge server (VGG16 back end)')
    parser.add_argument('--bind', default='192.168.2.1')
    parser.add_argument('--port', type=int, default=5005)
    parser.add_argument('--weights', required=True)
    parser.add_argument('--out_dir', default='data/ans')
    parser.add_argument('--device', default='cpu')
    parser.add_argument('--threads', type=int, default=0)
    return parser.parse_args()


def handle_control(msg, out_dir):
    kind = msg.get('type')
    if kind == 'TIME':
        return {'time': time.time()}
    if kind == 'SYNC_FILE':
        name = os.path.basename(str(msg.get('filename', '')))
        if not name:
            return {'ok': False, 'error': 'empty filename'}
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, name)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(msg.get('content', ''))
        print('synced %s' % path)
        return {'ok': True, 'path': path}
    return {'ok': False, 'error': 'unknown request %r' % (kind,)}


def main():
    args = parse_args()
    if args.threads > 0:
        torch.set_num_threads(args.threads)
    device = torch.device(args.device)
    model = load_vgg16(args.weights).to(device)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((args.bind, args.port))
    sock.listen(4)
    print('ANS server on %s:%d (torch %s, device %s)' % (args.bind, args.port, torch.__version__, device))

    served = 0
    with torch.inference_mode():
        while True:
            conn, addr = sock.accept()
            try:
                conn.settimeout(30.0)
                raw = recv_msg(conn)
                if raw is None:
                    continue
                msg = pickle.loads(raw)
                if isinstance(msg, dict):
                    reply = handle_control(msg, args.out_dir)
                else:
                    partition, tensor = msg
                    t0 = time.perf_counter()
                    out = model(tensor.to(device), server=True, partition=int(partition)).cpu()
                    reply = [out, time.perf_counter() - t0]
                    served += 1
                    if served == 1 or served % 100 == 0:
                        print('served %d inferences (last partition %d, %.1f ms)' % (
                            served, int(partition), reply[1] * 1e3))
                send_msg(conn, pickle.dumps(reply))
            except Exception as exc:
                print('request from %s failed: %r' % (addr, exc))
            finally:
                conn.close()


if __name__ == '__main__':
    main()
