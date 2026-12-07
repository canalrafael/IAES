#!/usr/bin/env python3
import argparse
import json
import os
import platform
import pickle
import time

import torch
import torchvision.transforms as transforms
from PIL import Image

from models.vgg16 import load_vgg16


def parse_args():
    parser = argparse.ArgumentParser(description='Profile VGG16 front-end delay per partition point')
    parser.add_argument('--weights', default='/mnt/ans/weights/vgg16-397923af.pth')
    parser.add_argument('--image', default='models/Golden_Retriever_Hund_Dog.jpg')
    parser.add_argument('--trials', type=int, default=10)
    parser.add_argument('--warmup', type=int, default=2)
    parser.add_argument('--out', default='/mnt/ans/profiles/vgg16FrontEndDelay_vm2.pkl')
    parser.add_argument('--tag', default='')
    return parser.parse_args()


def profile_vgg16(args):
    torch.set_num_threads(1)
    total_actions = 23
    delays = [0.0] * total_actions
    trials = {0: [0.0]}

    model = load_vgg16(args.weights)
    transform = transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(224),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])
    input_tensor = transform(Image.open(args.image).convert('RGB')).unsqueeze(0)

    print('profiling %d partitions, %d trials each (+%d warmup)' % (total_actions - 1, args.trials, args.warmup))
    with torch.inference_mode():
        for action in range(1, total_actions):
            times = []
            for i in range(args.warmup + args.trials):
                t0 = time.perf_counter()
                if action == total_actions - 1:
                    model(input_tensor)
                else:
                    model(input_tensor, server=False, partition=action)
                if i >= args.warmup:
                    times.append(time.perf_counter() - t0)
            delays[action] = sum(times) / len(times)
            trials[action] = times
            print('partition %2d: mean %8.2f ms  min %8.2f ms  max %8.2f ms' % (
                action, delays[action] * 1e3, min(times) * 1e3, max(times) * 1e3))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'wb') as f:
        pickle.dump(delays, f)
    stats_path = os.path.splitext(args.out)[0] + '.json'
    with open(stats_path, 'w') as f:
        json.dump({
            'tag': args.tag,
            'weights': args.weights,
            'image': args.image,
            'trials_per_partition': args.trials,
            'warmup': args.warmup,
            'torch': torch.__version__,
            'machine': platform.machine(),
            'partitions': {
                str(a): {'mean_s': delays[a], 'min_s': min(t), 'max_s': max(t), 'trials_s': t}
                for a, t in sorted(trials.items())
            },
        }, f, indent=2)
    print('saved %s and %s' % (args.out, stats_path))


if __name__ == '__main__':
    profile_vgg16(parse_args())
