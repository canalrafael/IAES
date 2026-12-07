import argparse
import json
import os
import platform
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import PIL
import torch
import torchvision
import torchvision.transforms as transforms
from PIL import Image

from models.vgg16 import load_vgg16


def main():
    parser = argparse.ArgumentParser(description='ANS environment check')
    parser.add_argument('--weights', default='/mnt/ans/weights/vgg16-397923af.pth')
    parser.add_argument('--image', default='models/Golden_Retriever_Hund_Dog.jpg')
    parser.add_argument('--split', type=int, default=10)
    args = parser.parse_args()

    print('python %s on %s' % (sys.version.split()[0], platform.machine()))
    print('torch %s, torchvision %s, numpy %s, pillow %s, threads %d' % (
        torch.__version__, torchvision.__version__, np.__version__, PIL.__version__, torch.get_num_threads()))

    t0 = time.perf_counter()
    model = load_vgg16(args.weights)
    print('weights loaded in %.1f s' % (time.perf_counter() - t0))

    with open('models/imagenet_class_index.json') as f:
        labels = json.load(f)
    transform = transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(224),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])
    x = transform(Image.open(args.image).convert('RGB')).unsqueeze(0)

    with torch.inference_mode():
        t0 = time.perf_counter()
        full = model(x)
        full_s = time.perf_counter() - t0
        mid = model(x, server=False, partition=args.split)
        split = model(mid, server=True, partition=args.split)

    top1 = int(torch.argmax(full).item())
    print('full local forward %.1f ms, top1 %d (%s)' % (full_s * 1e3, top1, labels[str(top1)][1]))
    print('split %d matches full: %s' % (args.split, bool(torch.allclose(full, split, atol=1e-4))))
    sys.exit(0 if top1 == 207 else 1)


if __name__ == '__main__':
    main()
