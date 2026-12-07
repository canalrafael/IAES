import csv
import json
import os


FIELDNAMES = [
    'run_id',
    'frame',
    'wall_ts',
    'phase',
    'contention_req',
    'contention_ack',
    'partition',
    'forced_sample',
    'est_delay_s',
    'front_profile_s',
    'local_delay_s',
    'offload_delay_s',
    'server_compute_s',
    'e2e_s',
    'tx_bytes',
    'offload_retries',
    'gt_class',
    'pred_top1',
    'top1_ok',
    'top5_ok',
    'image',
]

FLOAT_FIELDS = {
    'est_delay_s': 6,
    'front_profile_s': 6,
    'local_delay_s': 6,
    'offload_delay_s': 6,
    'server_compute_s': 6,
    'e2e_s': 6,
    'wall_ts': 3,
}


class ExperimentLogger:
    def __init__(self, run_id, output_dir):
        self.run_id = run_id
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)
        self.csv_path = os.path.join(self.output_dir, run_id + '.csv')
        self.meta_path = os.path.join(self.output_dir, run_id + '.json')
        self.csv_file = open(self.csv_path, 'w', newline='', encoding='utf-8')
        self.writer = csv.DictWriter(self.csv_file, fieldnames=FIELDNAMES)
        self.writer.writeheader()
        self.csv_file.flush()
        self.rows = 0

    def log_frame(self, **record):
        record['run_id'] = self.run_id
        for key, digits in FLOAT_FIELDS.items():
            if key in record and record[key] is not None:
                record[key] = round(float(record[key]), digits)
        for key in ('contention_req', 'contention_ack', 'forced_sample', 'top1_ok', 'top5_ok'):
            if key in record:
                record[key] = int(bool(record[key]))
        self.writer.writerow(record)
        self.csv_file.flush()
        self.rows += 1

    def write_meta(self, meta):
        with open(self.meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=2, sort_keys=True)

    def close(self):
        if not self.csv_file.closed:
            self.csv_file.flush()
            os.fsync(self.csv_file.fileno())
            self.csv_file.close()

    def read_files(self):
        out = {}
        for path in (self.csv_path, self.meta_path):
            if os.path.exists(path):
                with open(path, 'r', encoding='utf-8') as f:
                    out[os.path.basename(path)] = f.read()
        return out
