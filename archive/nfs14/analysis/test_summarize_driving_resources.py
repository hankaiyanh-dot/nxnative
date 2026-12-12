import unittest
from summarize_driving_resources import summarize

def row(t):
 return {'host_t_s':t,'observation_start_monotonic':t-270,'observation_complete_monotonic':t-270+.1,'observation_start_wall_time':100000+t,'observation_complete_wall_time':100000+t+.1,'resources':{'rusage_status':0,'cpu_user_ns':int(t*1e9),'cpu_system_ns':0,'sample_monotonic_ns':int((48000+t)*1e9),'resident_bytes':100,'physical_footprint_bytes':80,'lifetime_peak_footprint_bytes':150,'disk_read_bytes':int(t*10),'disk_written_bytes':int(t*2)}}
class ResourceTests(unittest.TestCase):
 def test_different_epoch_one_core_and_disk(self):
  s=summarize([row(t) for t in (369,371,372,401)])
  self.assertEqual(s['measurement_sample_count'],2);self.assertEqual(s['cpu_percent_one_core_100']['median'],100)
  self.assertEqual(s['disk_outer_bracket']['duration_s'],32);self.assertEqual(s['disk_outer_bracket']['deltas_bytes']['disk_read_bytes'],320)
 def test_invalid_rusage_excluded(self):
  bad=row(371);bad['resources']['rusage_status']=1;s=summarize([bad]);self.assertEqual(s['invalid_resource_row_indices'],[0])
 def test_wall_bracket_invalid(self):
  bad=row(371);bad['observation_complete_wall_time']-=10;self.assertEqual(summarize([bad])['measurement_sample_count'],0)
if __name__=='__main__':unittest.main()
