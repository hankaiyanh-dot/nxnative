"""Private CPU-only evidence audit. Never writes images or launches a game."""
import collections
import hashlib
import itertools
import json
from pathlib import Path
import re
import statistics
import sys

W = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(W.parent / 'present-aa-20261101/metrics-deps'))
import numpy as np
from PIL import Image

ROIS = {
    'pole_and_wires': [315, 90, 405, 280],
    'road_ahead': [435, 290, 700, 330],
    'road_near_left': [220, 440, 425, 650],
    'right_fence_and_shoulder': [930, 285, 1210, 450],
    'car_body_with_animated_reflections': [440, 330, 850, 620],
    'car_plate': [585, 520, 710, 580],
}
TIMING_KEYS = {'@t_s', '@frame_ms', '@presented_ms', '@gpu_ms', '@lib_new', '@pso_new'}


def nearest_rank(values, fraction):
    values = sorted(values)
    return values[min(len(values)-1, max(0, int(np.ceil(len(values)*fraction))-1))] if values else None


def load_rows(path):
    rows = collections.defaultdict(dict)
    for line in path.open():
        c = line.rstrip().split('\t')
        if len(c) == 3 and c[0].isdigit() and c[1] in TIMING_KEYS:
            rows[int(c[0])][c[1]] = float(c[2])
    return rows


def roi_pair(a, b, box):
    x0, y0, x1, y1 = box
    a = a[y0:y1, x0:x1].astype(np.float32)
    b = b[y0:y1, x0:x1].astype(np.float32)
    diff = np.abs(a-b)
    ga = a.mean(axis=2)
    gb = b.mean(axis=2)
    # One-sided gradients, compared within a fixed two-pixel interior. This
    # checks a small dominant integer displacement, not camera identity or IQ.
    ga = np.stack((np.diff(ga, axis=0)[:, :-1], np.diff(ga, axis=1)[:-1, :]), axis=2)
    gb = np.stack((np.diff(gb, axis=0)[:, :-1], np.diff(gb, axis=1)[:-1, :]), axis=2)
    h, w = ga.shape[:2]
    base = ga[2:h-2, 2:w-2]
    scores = []
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            score = float(np.mean(np.abs(base-gb[2+dy:h-2+dy, 2+dx:w-2+dx])))
            scores.append((score, abs(dx)+abs(dy), dx, dy))
    score, _, dx, dy = min(scores)
    return {'rgb_mean_absolute_difference_codes': float(diff.mean()),
            'pixel_fraction_any_channel_different': float(np.any(diff > 0, axis=2).mean()),
            'best_integer_shift_xy_within_2px': [dx, dy],
            'gradient_mean_absolute_difference_at_best_shift': score}


def audit(label):
    run = W / 'stationary-slow' / label
    if not (run / 'result.json').is_file():
        return None
    result = json.loads((run / 'result.json').read_text())
    rows = load_rows(run / 'frames.tsv')
    window = [(f, r) for f, r in sorted(rows.items()) if 350 <= r.get('@t_s', -1) < 380]
    telemetry = [json.loads(s) for s in (run / 'telemetry.jsonl').read_text().splitlines() if s.strip()]
    in_window = [r for r in telemetry if 350 <= r.get('host_t_s', -1) < 380]
    utilization = collections.defaultdict(list)
    for row in in_window:
        for device in row.get('gpu', []):
            for key, value in device.items():
                if isinstance(value, (int, float)):
                    utilization[key].append(value)
    log = (run / 'log.txt').read_text(errors='replace')
    samplers = collections.Counter(re.findall(r' bias=([^ ]+) aniso=([^ ]+)', log))
    sampler_frames = sorted(set(map(int, re.findall(r'\[pass\] F(\d+) .* bias=', log))))
    shots = []
    images = {}
    for target in (382, 384, 386):
        path = run / f'shot_{target}.0s.png'
        if not path.exists():
            shots.append({'file': path.name, 'exists': False})
            continue
        data = path.read_bytes()
        with Image.open(path) as im:
            size, mode = list(im.size), im.mode
            images[path.name] = np.asarray(im.convert('RGB'))
        # Telemetry stamps have a small file-tail/read delay. A local median
        # offset is an estimate of PNG completion time, never an exact source
        # frame identifier or exposure timestamp.
        local = [r for r in telemetry if target-4 <= r.get('host_t_s', -1) <= target+4]
        offsets = [r['wall_time']-r['host_t_s'] for r in local]
        completed = path.stat().st_mtime-statistics.median(offsets) if offsets else None
        nearest = min(rows, key=lambda f: abs(rows[f].get('@t_s', -1)-completed)) if completed is not None else None
        shots.append({'file': path.name, 'exists': True, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                      'png_size': size, 'png_mode': mode, 'planned_request_parent_elapsed_s': target,
                      'estimated_png_completion_host_t_s': completed,
                      'local_clock_offset_range_s': [min(offsets), max(offsets)] if offsets else None,
                      'nearest_completion_tsv_frame': nearest,
                      'nearest_completion_tsv_t_s': rows[nearest].get('@t_s') if nearest is not None else None})
    stability = []
    for a, b in itertools.combinations(images, 2):
        stability.append({'a': a, 'b': b, 'rois': {name: roi_pair(images[a], images[b], box) for name, box in ROIS.items()}})
    return {'label': label, 'reported_result': result,
            'window_frame_rows': len(window), 'window_first_last_t_s': [window[0][1]['@t_s'], window[-1][1]['@t_s']] if window else None,
            'window_full_frame_interval_sum_s': sum(r.get('@frame_ms', 0) for _, r in window)/1000,
            'window_discarded_present_rows': sum(r.get('@presented_ms') == -1 for _, r in window),
            'window_positive_shown_intervals_over_25ms': sum(r.get('@presented_ms', -1) > 25 for _, r in window),
            'window_synchronous_new_libraries': sum(r.get('@lib_new', 0) for _, r in window),
            'window_synchronous_new_pipelines': sum(r.get('@pso_new', 0) for _, r in window),
            'system_gpu_utilization_window': {key: {'n': len(v), 'median': statistics.median(v), 'p95': nearest_rank(v, .95), 'min': min(v), 'max': max(v)} for key, v in utilization.items()},
            'sampler_binding_counts': [{'bias': k[0], 'aniso': k[1], 'rows': n} for k, n in sorted(samplers.items())],
            'sampler_dump_frames': [{'frame': f, 'tsv_t_s': rows.get(f, {}).get('@t_s')} for f in sampler_frames],
            'shots': shots, 'rois_xyxy': ROIS, 'within_variant_roi_comparisons': stability,
            'limits': ['RGB differences and gradient alignment are stability observations, not image-quality rankings.',
                       'Integer displacement search is bounded to +/-2 pixels and does not prove exact simulation state identity.',
                       'PNG completion time is estimated from local telemetry wall/host offsets; it is not an exact screenshot source-frame mapping.',
                       'System GPU utilization includes unrelated desktop activity.',
                       'Stationary frames do not establish moving-scene aliasing or temporal stability.']}


def main():
    labels = sys.argv[1:] or ['stock1', 'sampler1', 'combined2']
    reports = [r for label in labels if (r := audit(label)) is not None]
    cross = []
    if any(r['label'] == 'stock1' for r in reports):
        for report in reports:
            if report['label'] == 'stock1':
                continue
            for target in (382, 384, 386):
                name = f'shot_{target}.0s.png'
                paths = [W / 'stationary-slow' / label / name for label in ('stock1', report['label'])]
                if not all(p.exists() for p in paths):
                    continue
                images = []
                for path in paths:
                    with Image.open(path) as im:
                        images.append(np.asarray(im.convert('RGB')))
                cross.append({'baseline': 'stock1', 'candidate': report['label'], 'file': name,
                              'rois': {key: roi_pair(images[0], images[1], box) for key, box in ROIS.items()},
                              'limit': 'Small-displacement observations only; sampler and resolution changes can alter gradient patterns, so this is not a quality score or automatic same-state acceptance.'})
    output = W / 'analysis/stationary-evidence.json'
    output.write_text(json.dumps({'reports': reports, 'cross_variant_geometry_observations': cross}, indent=2))
    print(json.dumps({'output': str(output), 'completed_variants': [r['label'] for r in reports],
                      'gpu_utilization': {r['label']: r['system_gpu_utilization_window'] for r in reports},
                      'all_expected_final_shots_present': {r['label']: len(r['shots']) == 3 and all(s['exists'] for s in r['shots']) for r in reports}}, indent=2))


if __name__ == '__main__':
    main()
