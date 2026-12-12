import tempfile
import unittest
from pathlib import Path
import summarize


class SummaryTest(unittest.TestCase):
    def test_delayed_gpu_and_discard_join_on_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'frames.tsv'
            path.write_text('1\t@t_s\t1.0\n1\t@frame_ms\t16\n2\t@t_s\t1.016\n2\t@frame_ms\t16\n1\t@gpu_ms\t8\n1\t@presented_ms\t-1\n2\t@gpu_ms\t9\n2\t@pres_at_ms\t1020\n')
            frames, bad = summarize.read_frames(path)
            result = summarize.summarize(frames, .9, 1.1, [])
            self.assertEqual(bad, 0)
            self.assertEqual(result['game_submission_gpu']['n'], 2)
            self.assertEqual(result['game_submission_gpu']['mean_ms'], 8.5)
            self.assertEqual(result['discarded_game_frames'], 1)
            self.assertEqual(result['actual_present_interval_native']['n'], 0)

    def test_capture_exclusion_does_not_bridge_display_gaps(self):
        frames = {i: {'@t_s': t, '@pres_at_ms': t * 1000, '@presented_ms': 100,
                      '@frame_ms': 100, '@gpu_ms': 4} for i, t in enumerate([1.0, 1.1, 1.2, 2.0, 2.1])}
        result = summarize.summarize(frames, .95, 2.2, [(1.15, 1.9), (1.8, 1.95)])
        self.assertEqual(result['game_frames'], 4)
        self.assertEqual(result['excluded_union_host_seconds'], [[1.15, 1.95]])
        self.assertEqual(result['actual_displayed_timestamp_gaps']['n'], 2)
        self.assertAlmostEqual(result['actual_displayed_timestamp_gaps']['max_ms'], 100)

    def test_discard_is_retained_in_adjacent_valid_timestamp_gap(self):
        frames = {1: {'@t_s': 1, '@pres_at_ms': 1000, '@presented_ms': 16},
                  2: {'@t_s': 1.016, '@presented_ms': -1},
                  3: {'@t_s': 1.033, '@pres_at_ms': 1033}}
        result = summarize.summarize(frames, .9, 1.1, [])
        self.assertEqual(result['actual_displayed_timestamp_gaps']['over_25ms'], 1)
        self.assertEqual(result['discarded_game_frames'], 1)

    def test_physical_states_are_spans_not_press_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'physical.keys'
            path.write_text('f10:ZR~f3,\nf20:ZR+L0.50/0.00~f2,\n')
            frames = {i: {'@t_s': i / 60} for i in range(30)}
            result = summarize.physical_summary(path, frames, 0, 1)
            self.assertEqual(result['total_nonidle_states'], 2)
            self.assertEqual(result['window_frames_with_any_physical_input'], 5)

    def test_resource_window_uses_controller_offset_and_chronological_endpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'process-samples.jsonl'
            path.write_text('\n'.join([
                '{"elapsed_s":0,"cpu_percent":300,"rss_kib":1024}',
                '{"elapsed_s":5,"cpu_percent":200,"rss_kib":4096}',
                '{"elapsed_s":10,"cpu_percent":250,"rss_kib":2048}']))
            result = summarize.process_samples(path, 5.5, 10.5, .6)
            self.assertEqual(result['cpu_percent_ps']['n'], 1)
            self.assertEqual(result['cpu_percent_ps']['p50'], 200)
            self.assertEqual(result['rss_mib']['first'], 4)


if __name__ == '__main__':
    unittest.main()
