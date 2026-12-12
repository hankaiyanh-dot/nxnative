"""Private CPU-only evidence audit; reads images but never rewrites them."""
import collections
import hashlib
import importlib.util
import itertools
import json
import math
from pathlib import Path
import re
import statistics
import sys
import time

sys.dont_write_bytecode = True
W = Path(__file__).resolve().parent
LIVE = W / 'live-visible'
sys.path.insert(0, str(W.parent / 'present-aa-20261101/metrics-deps'))
import numpy as np
from PIL import Image

helper = W.parent / 'integrated-20261102/analysis/audit_stationary.py'
spec = importlib.util.spec_from_file_location('private_roi_helper', helper)
roi = importlib.util.module_from_spec(spec); spec.loader.exec_module(roi)


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(1024*1024), b''):
            h.update(b)
    return h.hexdigest()


def tree(path):
    return {str(p.relative_to(path)): sha(p) for p in sorted(path.rglob('*')) if p.is_file()}


def pct(values, p):
    a = sorted(values)
    return a[min(len(a)-1, max(0, math.ceil(len(a)*p/100)-1))] if a else None


def rows(path):
    out = collections.defaultdict(dict)
    probes = {'@t_s', '@frame_ms', '@presented_ms', '@gpu_ms', '@lib_new', '@pso_new'}
    for line in path.open():
        c = line.rstrip().split('\t')
        if len(c) == 3 and c[0].isdigit() and c[1] in probes:
            out[int(c[0])][c[1]] = float(c[2])
    return out


def present_buckets(lines, timing, observations):
    markers = []
    for i, line in enumerate(lines):
        m = re.search(r'\[nvn\] (?:timing up to frame |frame )(\d+):', line)
        if m:
            frame = int(m[1])
            if '@t_s' in timing.get(frame, {}):
                markers.append((i, frame))
    buckets = []
    for i, line in enumerate(lines):
        m = re.search(r'present command buffer GPU time over 600 presents .*p50 ([\d.]+) ms, p95 ([\d.]+) ms, max ([\d.]+) ms', line)
        if not m:
            continue
        before = [(li, f) for li, f in markers if li < i]
        after = [(li, f) for li, f in markers if li > i]
        interval = None
        if before and after:
            f0, f1 = before[-1][1], after[0][1]
            lo = timing[f0]['@t_s']-0.1
            hi = timing[f1]['@t_s']+0.1
            interval = [lo, hi]
        live = [o for o in observations if o.get('event') == 'present_gpu_summary' and o.get('line') == line
                and o.get('latest_host_stamp') and (interval is None or interval[0]-1 <= o['latest_host_stamp']['t_s'] <= interval[1]+1)]
        bucket = {'log_line_1based': i+1, 'line': line,
                  'gpu_ms': {'p50': float(m[1]), 'p95': float(m[2]), 'max': float(m[3])},
                  'retrospective_end_host_time_bracket_s': interval,
                  'bracket_method': 'Nearest preceding/following ordered main-frame log markers mapped to TSV @t_s, expanded by 0.1 s for frame-boundary/callback ordering. This is a retrospective bracket, not a live timestamp.',
                  'realtime_observations': live}
        if buckets:
            bucket['retrospective_start_host_time_bracket_s'] = buckets[-1]['retrospective_end_host_time_bracket_s']
        start = bucket.get('retrospective_start_host_time_bracket_s')
        bucket['entire_bucket_conservatively_in_350_380'] = bool(start and interval and start[0] >= 350 and interval[1] < 380)
        bucket['end_bracket_wholly_in_361_379'] = bool(interval and 361 <= interval[0] and interval[1] <= 379)
        bucket['realtime_end_in_361_379'] = any(361 <= o['latest_host_stamp']['t_s'] <= 379 for o in live)
        buckets.append(bucket)
    selected = [b for b in buckets if b['entire_bucket_conservatively_in_350_380'] and
                (b['end_bracket_wholly_in_361_379'] or b['realtime_end_in_361_379'])]
    return buckets, selected


def analyze(label, pins, observations):
    run = LIVE / label
    reported = json.loads((run / 'result.json').read_text())
    timing = rows(run / 'frames.tsv')
    sel = [r for _, r in sorted(timing.items()) if 350 <= r.get('@t_s', -1) < 380]
    calculated = {'frames': len(sel), 'fps': round(len(sel)/30, 1),
                  'dropped': sum(r.get('@presented_ms') == -1 for r in sel),
                  'over_budget': sum(r.get('@frame_ms', 0) > 25 for r in sel)}
    for name, key in [('frame', '@frame_ms'), ('shown', '@presented_ms'), ('gpu', '@gpu_ms')]:
        a = [r[key] for r in sel if r.get(key, -1) > 0]
        for p in (50, 95, 99): calculated[f'{name}_p{p}'] = round(pct(a, p), 2) if a else None
        calculated[f'{name}_max'] = round(max(a), 2) if a else None
    mismatches = {k: {'calculated': v, 'reported': reported['measurement'].get(k)} for k, v in calculated.items()
                  if reported['measurement'].get(k) != v}
    telemetry = [json.loads(l) for l in (run / 'telemetry.jsonl').read_text().splitlines() if l.strip()]
    gpu = collections.defaultdict(list)
    for t in telemetry:
        if 350 <= t.get('host_t_s', -1) < 380:
            for d in t.get('gpu', []):
                for k, v in d.items():
                    if isinstance(v, (int, float)): gpu[k].append(v)
    lines = (run / 'log.txt').read_text(errors='replace').splitlines()
    all_buckets, selected = present_buckets(lines, timing, [o for o in observations if o.get('variant') == label])
    shots, images = [], {}
    for shot in reported['shots']:
        path = run / shot['request']['file']
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            size = list(im.size)
            if shot['request']['planned_parent_elapsed_s'] > 380:
                images[path.name] = np.asarray(im.convert('RGB'))
        shots.append({'file': path.name, 'sha256': sha(path), 'hash_matches_run_record': sha(path) == shot['sha256'],
                      'png_size': size, 'request_host_stamp': shot['request']['latest_host_stamp'],
                      'estimated_completion_host_t_s': shot.get('estimated_png_completion_host_t_s'),
                      'planned_parent_elapsed_s': shot['request']['planned_parent_elapsed_s']})
    within = [{'a': a, 'b': b, 'rois': {name: roi.roi_pair(images[a], images[b], box) for name, box in roi.ROIS.items()}}
              for a, b in itertools.combinations(images, 2)]
    dump_frames = sorted(set(map(int, re.findall(r'\[pass\] F(\d+) .* bias=', '\n'.join(lines)))))
    return {'label': label, 'independently_calculated_measurement': calculated, 'measurement_mismatches': mismatches,
            'window_first_last_t_s': [sel[0]['@t_s'], sel[-1]['@t_s']],
            'window_full_frame_interval_sum_s': sum(r.get('@frame_ms', 0) for r in sel)/1000,
            'window_positive_shown_intervals_over_25ms': sum(r.get('@presented_ms', -1) > 25 for r in sel),
            'window_new_sync_libraries': sum(r.get('@lib_new', 0) for r in sel),
            'window_new_sync_pipelines': sum(r.get('@pso_new', 0) for r in sel),
            'system_gpu_utilization_350_380': {k: {'n': len(v), 'median': statistics.median(v), 'min': min(v), 'max': max(v)} for k, v in gpu.items()},
            'shots': shots, 'all_final_requests_and_estimated_completions_after_window': all(s['request_host_stamp']['t_s'] >= 380 and s['estimated_completion_host_t_s'] >= 380 for s in shots if s['planned_parent_elapsed_s'] > 380),
            'sampler_dump_frames': [{'frame': f, 't_s': timing.get(f, {}).get('@t_s')} for f in dump_frames],
            'sampler_dump_after_window': bool(dump_frames) and all(timing.get(f, {}).get('@t_s', -1) >= 380 for f in dump_frames),
            'within_variant_geometry_observations': within,
            'present_gpu_realtime_observation_count': sum(o.get('event') == 'present_gpu_summary' and o.get('variant') == label for o in observations),
            'selected_present_gpu_buckets': selected, 'present_gpu_buckets_near_window': [b for b in all_buckets if b['retrospective_end_host_time_bracket_s'] and 340 <= b['retrospective_end_host_time_bracket_s'][0] <= 390],
            'run_automatic_checks': reported['checks'], 'host_exit': reported['host_exit'],
            'graceful_exit_logged': reported['graceful_exit_logged'], 'red_messages': reported['red_messages'],
            'sampler_bindings': reported['sampler_bindings'], 'ssaa_logs': reported['ssaa_logs']}, images


def main():
    pins_file = next(LIVE.glob('pins-*.json'))
    pins = json.loads(pins_file.read_text())
    observations = [json.loads(l) for l in (W / 'present-gpu-observed.jsonl').read_text().splitlines() if l.strip()]
    reports, pictures = {}, {}
    for label in ('off2', 'on2'):
        reports[label], pictures[label] = analyze(label, pins, observations)
    cross = []
    for name in pictures['off2'].keys() & pictures['on2'].keys():
        cross.append({'file': name, 'rois': {key: roi.roi_pair(pictures['off2'][name], pictures['on2'][name], box) for key, box in roi.ROIS.items()}})
    save_checks = {path: tree(Path(path)) == before for path, before in pins['source_saves'].items()}
    output = {'created_wall_time': time.time(), 'pins_file': str(pins_file), 'candidate_pin': pins['readiness'],
              'source_saves_match_original_pre_run_hashes_now': save_checks, 'reports': reports,
              'final_scene_review': {'approximate_same_stationary_start_scene_supported': True,
                  'observations': 'Final 382 s views show 0 mph, neutral, 8.4 Miles, same car and visually aligned road/pole/sign landmarks. Lighting/reflections and race clocks vary; the displayed clocks differ by about 1.33 s.',
                  'independent_six_image_review': 'Second read-only reviewer checked all six final images: both variants show Grand Ocean Road, neutral, 0 mph, 8.4 Miles, 6th, 0 bounty; car/plate, road centerline, pole, sign and fence are approximately aligned and each three-image group is stable. Race clocks differ by about 1.2-1.3 s.',
                  'strict_same_pose_established': False, 'identical_source_frames_between_live_runs_established': False,
                  'cross_variant_roi_observations': sorted(cross, key=lambda x: x['file']),
                  'quality_claim': 'No causal image-quality ranking or dynamic-AA claim is inferred from ROI differences or sharpness.'},
              'gpu_measurement_scope': {'nvn_gpu_ms': 'hle_nvn.c:1923 reads mtl_gpu_ms(frame-8), whose ring is filled by gpu_tag_done for main/segment command buffers (nvn_mtl.m:1422-1446,1531,10887).',
                  'present_cb_gpu_ms': 'The separate present_now Metal4 feedback calls present_gpu_note only, not gpu_tag_done (nvn_mtl.m:11896-11901); its 600-present quantiles therefore supplement rather than duplicate this present cost in @gpu_ms.',
                  'present_sample_filter': 'present_gpu_note accepts 600 positive durations below one second, skipping invalid durations. Its log says 600 presents; treat these as 600 accepted feedback samples, not an independent assertion that every displayed frame was counted.',
                  'addition_limit': 'Do not add medians or percentiles: frame-tagged NVN samples and 600-present asynchronous buckets are different sample populations.',
                  'off2_realtime_collection_missing': True,
                  'off2_recovery_scope': 'Any off2 bucket below is a retrospective interval bracket from ordered frame markers and TSV, not an invented real-time collection timestamp.'},
              'monitor_status': {'finished': any(o.get('event') == 'monitor_finished' for o in observations), 'start_events': [o for o in observations if o.get('event') == 'monitor_started']},
              'limits': ['Only stock sampler, DM_UPSCALE=2, SSAA-off/on live runs were executed; no full six-cell game matrix is claimed.',
                         'Only a short stationary scene is validated; moving gameplay quality and long-duration stability are separate.',
                         'System GPU utilization includes desktop work; raw zero readings are retained.',
                         'Present bucket endpoints are approximate, with conservative retrospective brackets where available. No precise incremental-cost claim is made.',
                         'PNG completion estimates and request TSV stamps do not identify an exact source frame.']}
    destination = W / 'visible-pair-analysis.json'
    temp = destination.with_suffix('.json.tmp'); temp.write_text(json.dumps(output, indent=2, ensure_ascii=False) + '\n'); temp.replace(destination)
    print(json.dumps({'output': str(destination), 'save_hashes_all_unchanged': all(save_checks.values()),
                      'metrics_match': {k: not v['measurement_mismatches'] for k, v in reports.items()},
                      'gpu_window': {k: v['system_gpu_utilization_350_380'].get('Device Utilization %') for k, v in reports.items()},
                      'present_selected': {k: [{'end_bracket': b['retrospective_end_host_time_bracket_s'], 'gpu_ms': b['gpu_ms'], 'realtime': bool(b['realtime_observations'])} for b in v['selected_present_gpu_buckets']] for k, v in reports.items()}}, indent=2))


if __name__ == '__main__':
    main()
