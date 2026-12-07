#!/usr/bin/env python3
import argparse
import csv
import glob
import os
from collections import Counter, OrderedDict


def mean(values):
    return sum(values) / len(values) if values else float('nan')


def summarize(path):
    with open(path, newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    print('== %s (%d frames)' % (os.path.basename(path), len(rows)))
    if not rows:
        return
    phases = OrderedDict()
    for row in rows:
        phases.setdefault(row['phase'], []).append(row)
    print('  %-9s %5s %9s %9s %9s %9s %6s %6s  %s' % (
        'phase', 'n', 'local_ms', 'offld_ms', 'server_ms', 'e2e_ms', 'top1%', 'ack%', 'top partitions'))
    for phase, items in phases.items():
        get = lambda key: [float(r[key]) for r in items]
        parts = Counter(int(r['partition']) for r in items).most_common(4)
        print('  %-9s %5d %9.1f %9.1f %9.1f %9.1f %6.1f %6.1f  %s' % (
            phase, len(items),
            mean(get('local_delay_s')) * 1e3,
            mean(get('offload_delay_s')) * 1e3,
            mean(get('server_compute_s')) * 1e3,
            mean(get('e2e_s')) * 1e3,
            100.0 * mean(get('top1_ok')),
            100.0 * mean(get('contention_ack')),
            ' '.join('%d:%d' % p for p in parts)))


def main():
    parser = argparse.ArgumentParser(description='Per-phase summary of ANS run CSVs')
    parser.add_argument('paths', nargs='*', default=['/srv/ans_nfs/results'])
    args = parser.parse_args()
    files = []
    for path in args.paths:
        if os.path.isdir(path):
            files.extend(sorted(glob.glob(os.path.join(path, '*.csv'))))
        else:
            files.append(path)
    for path in files:
        summarize(path)


if __name__ == '__main__':
    main()
