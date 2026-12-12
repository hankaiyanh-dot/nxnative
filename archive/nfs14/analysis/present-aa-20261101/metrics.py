#!/usr/bin/env python3
"""Private same-input present-filter analysis. No game launch, uploads, or public assets.

Encoded RGB samples are compared with an independent float block mean. The temporal
metric is RMS((output_t - area_t) - (output_t-1 - area_t-1)); it subtracts the moving
reference and must not be described as uncompensated motion or perceptual flicker.
This isolates output filtering of an existing 2x render, not 1x-versus-2x rendering,
temporal AA, motion-vector correctness, compositor pacing, or physical display quality.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

W = Path(__file__).resolve().parent
sys.path.insert(0, str(W / 'metrics-deps'))
SIZES = [(1280, 720), (1920, 1080)]
EXPECTED = list(range(36510, 36534))


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def dependencies():
    try:
        import numpy as np
        from PIL import Image
    except ImportError as exc:
        raise SystemExit('Metrics need NumPy and Pillow. Install only into the private metrics-deps folder using the command in README.md. Missing: ' + str(exc))
    return np, Image


def area_mean(rgb, factor, np):
    h, w, channels = rgb.shape
    if channels != 3 or w % factor or h % factor:
        raise ValueError('reference requires RGB and exact integer dimension ratios')
    return rgb.reshape(h // factor, factor, w // factor, factor, 3).mean(axis=(1, 3), dtype=np.float64)


def bounds(size, rect):
    w, h = size
    if not (len(rect) == 4 and 0 <= rect[0] < rect[2] <= 1 and 0 <= rect[1] < rect[3] <= 1):
        raise ValueError('ROI must be normalized x0,y0,x1,y1 within [0,1]')
    return [int(math.floor(rect[0] * w)), int(math.floor(rect[1] * h)), int(math.ceil(rect[2] * w)), int(math.ceil(rect[3] * h))]


def regions(size, roi_spec):
    w, h = size
    return {'global': [0, 0, w, h], **{name: bounds(size, value['rect']) for name, value in roi_spec['regions'].items()}}


def statistics(error, boxes, np, psnr=True):
    out = {}
    for name, (x0, y0, x1, y1) in boxes.items():
        e = error[y0:y1, x0:x1]
        mse = float(np.mean(e * e))
        row = {'mse_rgb_code_values_squared': mse, 'rms_rgb_code_values': math.sqrt(mse), 'max_abs_rgb_code_values': float(np.max(np.abs(e)))}
        if psnr:
            row['psnr_db'] = 10 * math.log10(255 * 255 / mse) if mse else None
            row['psnr_infinite'] = mse == 0
        out[name] = row
    return out


def summary(rows, np, psnr=True):
    result = {}
    if not rows:
        return result
    for region in rows[0]:
        mses = [r[region]['mse_rgb_code_values_squared'] for r in rows]
        mse = float(np.mean(mses))
        result[region] = {'mean_mse_rgb_code_values_squared': mse, 'aggregate_rms_rgb_code_values': math.sqrt(mse),
                          'worst_sample_rms_rgb_code_values': max(r[region]['rms_rgb_code_values'] for r in rows)}
        if psnr:
            result[region]['psnr_db_from_mean_mse'] = 10 * math.log10(255 * 255 / mse) if mse else None
    return result


def self_check(np):
    a = np.arange(6 * 6 * 3, dtype=np.uint8).reshape(6, 6, 3)
    for f in (2, 3):
        ref = area_mean(a, f, np)
        direct = np.array([[[sum(int(a[y + iy, x + ix, c]) for iy in range(f) for ix in range(f)) / (f * f)
                              for c in range(3)] for x in range(0, 6, f)] for y in range(0, 6, f)])
        if not np.array_equal(ref, direct):
            raise AssertionError('independent block-mean self-check failed')
    z = np.zeros((2, 2, 3))
    if statistics(z, {'all': [0, 0, 2, 2]}, np)['all']['mse_rgb_code_values_squared'] != 0:
        raise AssertionError('zero-error metric failed')
    before, after = np.full((2, 2, 3), 0.25), np.full((2, 2, 3), 0.75)
    residual = statistics(after - before, {'all': [0, 0, 2, 2]}, np, psnr=False)['all']['rms_rgb_code_values']
    if residual != 0.5:
        raise AssertionError('temporal residual RMS self-check failed')
    return {'block_mean_factors': [2, 3], 'zero_error_metric': 'pass', 'temporal_residual_rms': residual}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--gpu-tool', type=Path, help='built present-filter test CLI supporting --input --output --width --height [--reference-linear]')
    ap.add_argument('--input-dir', type=Path, default=W / 'run/box2-1/raw')
    ap.add_argument('--out-dir', type=Path, default=W / 'analysis')
    ap.add_argument('--rois', type=Path, default=W / 'rois.json')
    ap.add_argument('--limit', type=int, default=24, choices=range(1, 25))
    ap.add_argument('--existing-outputs', action='store_true', help='analyze already generated outputs; no GPU commands')
    ap.add_argument('--self-check', action='store_true', help='only check the independent reference with tiny synthetic arrays')
    args = ap.parse_args()
    np, Image = dependencies()
    checked = self_check(np)
    if args.self_check:
        print(json.dumps(checked))
        return 0
    if not args.existing_outputs and (not args.gpu_tool or not args.gpu_tool.is_file()):
        ap.error('a built --gpu-tool is required unless --existing-outputs is given')
    frames = [(f, args.input_dir / f'f_{f}.png') for f in EXPECTED[:args.limit]]
    missing = [str(p) for _, p in frames if not p.is_file()]
    if missing:
        raise SystemExit('missing source frames: ' + ', '.join(missing))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    if (args.out_dir / 'metrics.json').exists():
        raise SystemExit('metrics.json already exists; use a new private --out-dir to preserve the previous analysis')
    roi_spec = json.loads(args.rois.read_text())
    report = {'created_wall_time': time.time(), 'source_size': [3840, 2160], 'source_frames': [], 'rois': roi_spec,
              'reference_self_check': checked, 'numpy_version': np.__version__, 'pillow_version': Image.__version__,
              'gpu_tool_sha256': sha(args.gpu_tool) if args.gpu_tool else None, 'targets': {}, 'source_variation': [],
              'formulas': {'area_reference': 'float64 arithmetic mean of each non-overlapping fxf block of raw encoded RGB8 samples; no rounding before metrics',
                           'mse': 'mean over RGB channels and pixels of (GPU_output8 - area_reference_float)^2',
                           'psnr': '10*log10(255^2/MSE); JSON null plus psnr_infinite when MSE=0',
                           'temporal_residual_rms': 'sqrt(mean(((GPU_t-area_t) - (GPU_t-1-area_t-1))^2)); no optical flow, no motion-vector assumptions'},
              'limitations': ['Same 3840x2160 source bytes feed both filters; this isolates spatial output filtering of a 2x render.',
                              'No matched 1x-render source exists in this test. No claim about full 1x versus 2x anti-aliasing benefit.',
                              'Area mean in encoded RGB is a filter reference, not linear-light or perceptual ground truth.',
                              'PNG outputs are quantized RGB8. Error to float reference includes up to about half a code value of rounding.',
                              'Temporal residual measures changes in filter approximation error relative to each moving reference frame; it is not a direct flicker score.',
                              'Consecutive screenshots can stall playback; frame ordering and variation do not prove normal-time motion cadence or display timing.',
                              'ROI names are evidence only after rois.reviewed is true and the actual first/middle/last frames have been visually checked.',
                              'UI/HUD, reflections, shadows and texture detail can enter ROIs. Any softness-versus-shimmer judgement requires visual review.']}
    if not roi_spec.get('reviewed'):
        report['limitations'].append('Current ROI coordinates are provisional candidates; local region statistics must not yet be attributed to car/guardrail/far-detail content.')
    for size in SIZES:
        label = f'{size[0]}x{size[1]}'
        report['targets'][label] = {'factor': 3840 // size[0], 'pixel_regions': regions(size, roi_spec), 'frames': [], 'temporal_pairs': [], 'control_2_to_1': []}
    previous_raw = None
    previous_errors = {}
    previous_areas = {}
    command_log = (args.out_dir / 'gpu-commands.jsonl').open('x') if not args.existing_outputs else None
    gpu_env = {k: v for k, v in os.environ.items() if not k.startswith('DM_')}
    gpu_env.update(DM_METAL_HUD='0', DM_PRESENT_UPSCALE='0')
    try:
        for frame, source in frames:
            with Image.open(source) as im:
                if im.size != (3840, 2160):
                    raise ValueError(f'{source.name}: expected raw 3840x2160; got {im.size}')
                raw = np.asarray(im.convert('RGB')).copy()
            report['source_frames'].append({'frame': frame, 'sha256': sha(source), 'bytes': source.stat().st_size})
            if previous_raw is not None:
                delta = raw.astype(np.int16) - previous_raw.astype(np.int16)
                report['source_variation'].append({'from': frame - 1, 'to': frame, 'rms_rgb_code_values': math.sqrt(float(np.mean(delta.astype(np.float64) ** 2))),
                                                   'fraction_pixels_changed': float(np.mean(np.any(delta != 0, axis=2)))})
            previous_raw = raw
            for size in SIZES:
                label = f'{size[0]}x{size[1]}'
                target = report['targets'][label]
                factor = target['factor']
                area = area_mean(raw, factor, np)
                row = {'frame': frame, 'filters': {}}
                outputs = {}
                for mode in ('box', 'linear'):
                    destination = args.out_dir / label / mode / f'f_{frame}.png'
                    if not args.existing_outputs:
                        if destination.exists():
                            raise ValueError(f'output already exists, refusing untracked reuse: {destination}')
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        cmd = [str(args.gpu_tool.resolve()), '--input', str(source.resolve()), '--output', str(destination.resolve()), '--width', str(size[0]), '--height', str(size[1])]
                        if mode == 'linear':
                            cmd.append('--reference-linear')
                        completed = subprocess.run(cmd, env=gpu_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30)
                        command_log.write(json.dumps({'frame': frame, 'target': label, 'mode': mode, 'command': cmd, 'returncode': completed.returncode, 'output_tail': completed.stdout[-2500:]}) + '\n')
                        command_log.flush()
                        if completed.returncode:
                            raise RuntimeError(f'GPU tool failed for {frame}/{label}/{mode}; see gpu-commands.jsonl')
                    with Image.open(destination) as im:
                        if im.size != size:
                            raise ValueError(f'{destination}: expected {size}, got {im.size}')
                        gpu = np.asarray(im.convert('RGB')).astype(np.float64)
                    outputs[mode] = gpu
                    error = gpu - area
                    row['filters'][mode] = {'output_sha256': sha(destination), 'regions': statistics(error, target['pixel_regions'], np)}
                    prev_key = (label, mode)
                    if prev_key in previous_errors:
                        pair = next((p for p in target['temporal_pairs'] if p['to'] == frame), None)
                        if pair is None:
                            pair = {'from': frame - 1, 'to': frame, 'filters': {}}
                            target['temporal_pairs'].append(pair)
                        pair['filters'][mode] = statistics(error - previous_errors[prev_key], target['pixel_regions'], np, psnr=False)
                    previous_errors[prev_key] = error
                if label in previous_areas:
                    target['temporal_pairs'][-1]['reference_motion_rms_rgb_code_values'] = math.sqrt(float(np.mean((area - previous_areas[label]) ** 2)))
                previous_areas[label] = area
                if factor == 2:
                    diff = np.abs(outputs['box'] - outputs['linear'])
                    target['control_2_to_1'].append({'frame': frame, 'max_abs_byte_difference': float(diff.max()), 'fraction_pixels_different': float(np.mean(np.any(diff != 0, axis=2))),
                                                    'byte_identical': bool(np.all(diff == 0)), 'equivalent_within_one_code_value': bool(np.all(diff <= 1))})
                target['frames'].append(row)
            print(f'analyzed source frame {frame}', flush=True)
    finally:
        if command_log:
            command_log.close()
    for target in report['targets'].values():
        target['aggregate'] = {mode: summary([r['filters'][mode]['regions'] for r in target['frames']], np) for mode in ('box', 'linear')}
        target['temporal_residual_aggregate'] = {mode: summary([p['filters'][mode] for p in target['temporal_pairs']], np, psnr=False) for mode in ('box', 'linear')}
        if target['control_2_to_1']:
            target['control_2_to_1_all_within_one_code_value'] = all(r['equivalent_within_one_code_value'] for r in target['control_2_to_1'])
    report['source_frames_vary'] = bool(report['source_variation'] and all(p['fraction_pixels_changed'] > 0 for p in report['source_variation']))
    (args.out_dir / 'metrics.json').write_text(json.dumps(report, indent=2, allow_nan=False))
    print(str(args.out_dir / 'metrics.json'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
