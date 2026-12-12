#!/usr/bin/env python3
"""Offline acceptance summary; reads local TSV/log/input, never runs a game.

Times are seconds on the host's @t_s / @pres_at_ms clock, NOT UTC or
controller wall time. Reconcile the launch-controller offset before supplying
them. No attempt is made to infer driving, focus, or scene type from FPS.
"""
import argparse
import bisect
import hashlib
import json
import math
import re
from pathlib import Path

METRICS = {'@t_s', '@frame_ms', '@gpu_ms', '@presented_ms', '@pres_at_ms',
           '@proc_cpu_ms', '@call_ms', '@display_ms'}


def describe(values):
    values = sorted(v for v in values if math.isfinite(v))
    if not values:
        return {'n': 0}
    def percentile(p):
        return values[max(0, math.ceil(len(values) * p) - 1)]
    return {'n': len(values), 'mean_ms': sum(values) / len(values),
            'p50_ms': percentile(.50), 'p95_ms': percentile(.95),
            'p99_ms': percentile(.99), 'max_ms': values[-1],
            'over_25ms': sum(v > 25 for v in values)}


def read_frames(path):
    frames = {}
    malformed = 0
    with path.open(errors='replace') as file:
        for line in file:
            parts = line.rstrip('\n').split('\t')
            if len(parts) != 3 or parts[1] not in METRICS:
                continue
            try:
                frame, value = int(parts[0]), float(parts[2])
                if not math.isfinite(value):
                    raise ValueError()
            except ValueError:
                malformed += 1
                continue
            frames.setdefault(frame, {})[parts[1]] = value
    return frames, malformed


def segments(start, end, exclusions):
    # Subtract the UNION of clipped exclusions, including overlapping captures.
    union = []
    for lo, hi in sorted(exclusions):
        lo, hi = max(start, lo), min(end, hi)
        if hi <= lo:
            continue
        if union and lo <= union[-1][1]:
            union[-1][1] = max(hi, union[-1][1])
        else:
            union.append([lo, hi])
    allowed, at = [], start
    for lo, hi in union:
        if lo > at:
            allowed.append((at, lo))
        at = hi
    if at < end:
        allowed.append((at, end))
    return allowed, union


def summarize(frames, start, end, exclusions):
    allowed, excluded = segments(start, end, exclusions)
    def segment_of(t):
        for index, (lo, hi) in enumerate(allowed):
            if lo <= t < hi:
                return index
        return None
    selected = [(frame, row) for frame, row in sorted(frames.items())
                if '@t_s' in row and segment_of(row['@t_s']) is not None]
    values = [row for _, row in selected]
    frame_times = [row['@frame_ms'] for row in values if row.get('@frame_ms', 0) > 0]
    gpu = [row['@gpu_ms'] for row in values if row.get('@gpu_ms', -1) >= 0]
    # Use actual presented timestamps on THEIR clock. Preserve discarded rows
    # separately: @presented_ms=-1 never belongs in percentile/FPS arithmetic.
    shown = sorted((row['@pres_at_ms'] / 1000, frame, row)
                   for frame, row in frames.items()
                   if row.get('@pres_at_ms', -1) > 0
                   and segment_of(row['@pres_at_ms'] / 1000) is not None)
    native_intervals = []
    for t, _, row in shown:
        iv = row.get('@presented_ms', 0)
        if iv > 0 and segment_of(t - iv / 1000) == segment_of(t):
            native_intervals.append(iv)
    # Adjacent valid timestamps span discarded frames too. Never bridge a
    # screenshot exclusion boundary. This complements the native interval rows,
    # whose following interval is unavailable when the prior frame was discarded.
    timestamp_gaps = [(b[0] - a[0]) * 1000 for a, b in zip(shown, shown[1:])
                      if segment_of(a[0]) == segment_of(b[0]) and b[0] > a[0]]
    seconds = sum(hi - lo for lo, hi in allowed)
    count_fps = len(shown) / seconds if seconds else None
    cadence_fps = 1000 * len(timestamp_gaps) / sum(timestamp_gaps) if timestamp_gaps and sum(timestamp_gaps) else None
    game_start = min((row['@t_s'] for row in values), default=None)
    game_end = max((row['@t_s'] for row in values), default=None)
    return {
        'requested_window_host_seconds': [start, end],
        'excluded_union_host_seconds': excluded,
        'eligible_segments_host_seconds': allowed,
        'eligible_seconds': seconds,
        'game_frames': len(selected),
        'observed_game_time_extent': [game_start, game_end],
        'game_frame_interval': describe(frame_times),
        'game_submission_gpu': describe(gpu),
        'gpu_missing_or_negative_frames': sum(row.get('@gpu_ms', -1) < 0 for row in values),
        'actual_present_interval_native': describe(native_intervals),
        'actual_displayed_timestamp_gaps': describe(timestamp_gaps),
        'actual_presented_frames': len(shown),
        'actual_presented_fps_count_per_eligible_second': count_fps,
        'actual_presented_fps_timestamp_cadence': cadence_fps,
        'discarded_game_frames': sum(row.get('@presented_ms') == -1 for row in values),
        'presentation_timestamp_missing_frames': sum(row.get('@pres_at_ms', -1) <= 0 for row in values),
        'notes': [
            'Frame-key merge preserves GPU/presentation rows written eight presents late.',
            'Game GPU excludes the separate presentation command buffer; the two queues can overlap and must not be summed.',
            'Game frame interval is start-to-start CPU-side pacing, not CPU utilization or actual display cadence.',
            'Native presentation interval skips nonpositive values; timestamp gaps bridge discarded frames and expose their display hold.',
            'Count FPS divides shown-frame count by eligible wall-clock time; boundaries can affect it by one frame per segment.',
            'No FPS statistic proves that a car moved or that the window remained frontmost.',
        ],
    }


def physical_summary(path, frames, start, end):
    if not path.is_file():
        return {'path': str(path), 'available': False}
    # DM_REC only emits held non-idle states. Overlapping states are impossible
    # in a normal recording; record exact spans, do not count lines as presses.
    parsed = []
    invalid = 0
    for line in path.read_text(errors='replace').splitlines():
        match = re.fullmatch(r'f(\d+):(.*?)~f(\d+),?', line.strip())
        if not match:
            if line.strip():
                invalid += 1
            continue
        lo, keys, duration = int(match[1]), match[2], int(match[3])
        parsed.append((lo, lo + duration, keys))
    frame_times = sorted((frame, row['@t_s']) for frame, row in frames.items() if '@t_s' in row)
    frame_ids = [frame for frame, _ in frame_times]
    def timestamp(frame):
        index = bisect.bisect_left(frame_ids, frame)
        if not frame_times or index == len(frame_times):
            return None
        return frame_times[index][1]
    in_window = []
    for lo, hi, keys in parsed:
        tlo, thi = timestamp(lo), timestamp(hi)
        if tlo is not None and thi is not None and tlo < end and thi >= start:
            in_window.append({'first_frame': lo, 'end_frame_exclusive': hi,
                              'start_host_s_approx': tlo, 'end_host_s_approx': thi,
                              'keys': keys})
    held = []
    for lo, hi, _ in sorted(parsed):
        if hi <= lo:
            continue
        if held and lo <= held[-1][1]:
            held[-1][1] = max(held[-1][1], hi)
        else:
            held.append([lo, hi])
    held_starts = [lo for lo, _ in held]
    def is_active(frame):
        index = bisect.bisect_right(held_starts, frame) - 1
        return index >= 0 and frame < held[index][1]
    active_frames = sum(1 for frame, t in frame_times if start <= t < end and is_active(frame))
    return {'path': str(path), 'available': True, 'bytes': path.stat().st_size,
            'sha256': sha256(path), 'total_nonidle_states': len(parsed),
            'malformed_lines': invalid, 'states_intersecting_window': len(in_window),
            'window_frames_with_any_physical_input': active_frames,
            'first_window_states': in_window[:10],
            'last_window_states': in_window[-10:],
            'input_source_contract': 'DM_REC records physical player-1 keyboard/controller/touch before DM_KEYS/DM_CTL scripted inputs are merged.',
            'evidence_limit': 'Physical input reached game reads; this alone cannot prove vehicle movement, non-menu context, frontmost status, or continuous driving.'}


CB = re.compile(r'present command buffer GPU time: mode=(\w+) metalfx=(\d+) epoch=(\d+) samples=(\d+) p50 ([\d.]+) ms, p95 ([\d.]+) ms, max ([\d.]+) ms')


def presentation_gpu(paths):
    bins = []
    for path in paths:
        for number, line in enumerate(path.read_text(errors='replace').splitlines(), 1):
            match = CB.search(line)
            if match:
                mode, fx, epoch, n, p50, p95, maximum = match.groups()
                bins.append({'log': str(path), 'line': number, 'mode': mode,
                             'metalfx': int(fx), 'epoch': int(epoch), 'samples': int(n),
                             'p50_ms': float(p50), 'p95_ms': float(p95), 'max_ms': float(maximum)})
    return {'bins': bins, 'time_alignment': 'Log summaries have no exact sample timestamps; bins are full-run references and are not claimed to belong only to the requested timing window.',
            'aggregation': 'Per-bin percentiles are not pooled percentiles. Raw presentation-command-buffer samples are not available; do not average bin percentiles into an alleged whole-run percentile.'}


def process_samples(path, start, end, offset):
    if not path.is_file():
        return {'path': str(path), 'available': False}
    rows = []
    for line in path.read_text(errors='replace').splitlines():
        try:
            row = json.loads(line)
            if start <= float(row['elapsed_s']) + offset < end:
                rows.append(row)
        except (ValueError, KeyError, TypeError):
            continue
    def simple(values):
        values = sorted(values)
        return ({'n': len(values), 'p50': values[max(0, math.ceil(len(values) * .5) - 1)],
                 'p95': values[max(0, math.ceil(len(values) * .95) - 1)],
                 'max': values[-1], 'first': values[0], 'last': values[-1]}
                if values else {'n': 0})
    cpu = [float(row['cpu_percent']) for row in rows if 'cpu_percent' in row]
    rss = [int(row['rss_kib']) / 1024 for row in rows if 'rss_kib' in row]
    result = {'path': str(path), 'available': True,
              'controller_to_host_offset_s_applied': offset,
              'cpu_percent_ps': simple(cpu), 'rss_mib': simple(rss),
              'notes': ['ps %CPU is its averaged process-CPU report, not per-frame CPU duration or whole-machine CPU occupancy; 100% corresponds to one CPU core.',
                        'RSS is resident process memory in unified memory, not traditional dedicated VRAM, not total Metal allocations, and not all system memory.',
                        'Resource sample alignment is approximate unless the controller-to-host clock offset was independently measured.']}
    if rows:
        result['sample_controller_elapsed_extent_s'] = [rows[0]['elapsed_s'], rows[-1]['elapsed_s']]
        result['rss_mib']['first'] = int(rows[0]['rss_kib']) / 1024
        result['rss_mib']['last'] = int(rows[-1]['rss_kib']) / 1024
        result['cpu_percent_ps']['first'] = float(rows[0]['cpu_percent'])
        result['cpu_percent_ps']['last'] = float(rows[-1]['cpu_percent'])
    return result


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session', type=Path)
    parser.add_argument('--start', type=float, required=True, help='host @t_s seconds, inclusive')
    parser.add_argument('--end', type=float, required=True, help='host seconds, exclusive')
    parser.add_argument('--exclude', action='append', default=[], metavar='START:END', help='host seconds; repeat for captures/known interference')
    parser.add_argument('--tsv', type=Path)
    parser.add_argument('--physical', type=Path)
    parser.add_argument('--log', type=Path, action='append', help='defaults to session/play/*.log and session/session/play/*.log')
    parser.add_argument('--controller-to-host-offset-s', type=float, default=0, help='add to process sample elapsed_s; 0 leaves launch-boundary approximation')
    parser.add_argument('--bin-seconds', type=float, default=300, help='also report consecutive stability bins; 0 disables')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not args.end > args.start:
        parser.error('--end must exceed --start')
    try:
        exclusions = [tuple(map(float, pair.split(':'))) for pair in args.exclude]
        if any(len(pair) != 2 or pair[1] < pair[0] for pair in exclusions):
            raise ValueError()
    except ValueError:
        parser.error('--exclude requires START:END seconds with END >= START')
    tsv = args.tsv or args.session / 'frame-times.tsv'
    physical = args.physical or args.session / 'physical.keys'
    logs = args.log or sorted(set(args.session.glob('session/play/*.log')) | set(args.session.glob('play/*.log')))
    frames, malformed = read_frames(tsv)
    result = {'purpose': 'real-play acceptance; mixed scenes/loading/menus may be included; not a controlled algorithm benchmark',
              'tsv': str(tsv), 'tsv_sha256': sha256(tsv), 'malformed_timing_rows': malformed,
              'timing': summarize(frames, args.start, args.end, exclusions),
              'physical_input': physical_summary(physical, frames, args.start, args.end),
              'presentation_command_buffer_gpu_full_run': presentation_gpu(logs),
              'process_resources': process_samples(args.session / 'process-samples.jsonl', args.start, args.end,
                                                   args.controller_to_host_offset_s)}
    if args.bin_seconds > 0:
        result['stability_bins'] = []
        start = args.start
        while start < args.end:
            end = min(args.end, start + args.bin_seconds)
            result['stability_bins'].append(summarize(frames, start, end, exclusions))
            start = end
    out = args.output or args.session / 'normal-play-summary.json'
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({'output': str(out), 'game_frames': result['timing']['game_frames'],
                      'actual_fps': result['timing']['actual_presented_fps_timestamp_cadence'],
                      'physical_states': result['physical_input'].get('total_nonidle_states')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
