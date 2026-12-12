"""Summarize private observations; this does not certify run acceptance."""
import argparse,json,math,statistics
from pathlib import Path

def stats(values):
 values=sorted(values)
 return {'count':len(values),'median':statistics.median(values) if values else None,'p95':values[max(0,math.ceil(.95*len(values))-1)] if values else None,'observed_peak':max(values) if values else None}

def summarize(rows,start=370.,end=400.):
 valid=[];invalid=[]
 required=('cpu_user_ns','cpu_system_ns','sample_monotonic_ns','resident_bytes','physical_footprint_bytes','lifetime_peak_footprint_bytes','disk_read_bytes','disk_written_bytes')
 for i,row in enumerate(rows):
  r=row.get('resources',{});a=row.get('observation_start_monotonic');b=row.get('observation_complete_monotonic');t=row.get('host_t_s');wa=row.get('observation_start_wall_time');wb=row.get('observation_complete_wall_time')
  if r.get('rusage_status')!=0 or any(not isinstance(r.get(k),(int,float)) or not math.isfinite(r[k]) or r[k]<0 for k in required) or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in (a,b,t,wa,wb)) or b<a or wb<wa or abs((wb-wa)-(b-a))>0.25:
   invalid.append(i);continue
  # Host stamp was read immediately before the observation; completion uses
  # elapsed wall time, not an independently sampled host clock.
  valid.append({'row':row,'resource':r,'host_start':t,'host_complete_approx':t+wb-wa,'index':i})
 valid.sort(key=lambda x:x['resource']['sample_monotonic_ns'])
 inside=[x for x in valid if x['host_start']>=start and x['host_complete_approx']<=end]
 intervals=[];bad_intervals=[]
 for a,b in zip(inside,inside[1:]):
  ra,rb=a['resource'],b['resource'];dt=rb['sample_monotonic_ns']-ra['sample_monotonic_ns'];dc=rb['cpu_user_ns']+rb['cpu_system_ns']-ra['cpu_user_ns']-ra['cpu_system_ns']
  if dt<=0 or dc<0:bad_intervals.append([a['index'],b['index']]);continue
  intervals.append({'from_row':a['index'],'to_row':b['index'],'duration_s':dt/1e9,'cpu_percent_one_core_100':100*dc/dt})
 before=[x for x in valid if x['host_complete_approx']<=start];after=[x for x in valid if x['host_start']>=end]
 disk=None
 if before and after:
  a,b=before[-1],after[0];ra,rb=a['resource'],b['resource'];duration=(rb['sample_monotonic_ns']-ra['sample_monotonic_ns'])/1e9
  delta={k:rb[k]-ra[k] for k in ('disk_read_bytes','disk_written_bytes')}
  disk={'from_row':a['index'],'to_row':b['index'],'host_start_bracket':[a['host_start'],b['host_start']],'duration_s':duration,'valid_nonnegative_deltas':duration>0 and all(v>=0 for v in delta.values()),'deltas_bytes':delta,'scope':'Outer bracket, may include IO before370 and after400; resource counter timestamps give actual duration.'}
 gpu={};memory=[];pressures=[];thermal=[]
 for x in inside:
  row=x['row'];r=x['resource']
  for n,device in enumerate(row.get('gpu',[])):
   for k,v in device.items():
    if isinstance(v,(int,float)):gpu.setdefault(f'device{n}:{k}',[]).append(v)
  for n,device in enumerate(row.get('gpu_statistics',[])):
   for k,v in device.items():
    if ('memory' in k.lower() or 'alloc' in k.lower()) and isinstance(v,(int,float)):memory.append({'row':x['index'],'device':n,'driver_field':k,'raw_value':v})
  if 'swap' in row or 'memory_pressure_level' in row:pressures.append({'row':x['index'],'host_t_s':x['host_start'],'swap':row.get('swap'),'memory_pressure_level':row.get('memory_pressure_level')})
  if 'system_thermal_state' in r:thermal.append({'row':x['index'],'state':r['system_thermal_state']})
 return {'window_host_s':[start,end],'run_acceptance':'NOT_ASSESSED','input_rows':len(rows),'invalid_resource_row_indices':invalid,'measurement_sample_count':len(inside),'measurement_boundaries':[{'row':x['index'],'host_start':x['host_start'],'host_complete_approx':x['host_complete_approx'],'resource_monotonic_ns':x['resource']['sample_monotonic_ns']} for x in ([inside[0],inside[-1]] if inside else [])],'cpu_intervals':intervals,'cpu_percent_one_core_100':stats([x['cpu_percent_one_core_100'] for x in intervals]),'invalid_cpu_intervals':bad_intervals,'resident_bytes':stats([x['resource']['resident_bytes'] for x in inside]),'physical_footprint_bytes':stats([x['resource']['physical_footprint_bytes'] for x in inside]),'lifecycle_peak_footprint_bytes_at_samples':max([x['resource']['lifetime_peak_footprint_bytes'] for x in inside],default=None),'disk_outer_bracket':disk,'global_gpu_utilization':{k:stats(v) for k,v in gpu.items()},'aggregate_driver_gpu_memory_raw_not_process_vram':memory,'pressure_and_swap_raw':pressures,'system_thermal_state_not_temperature':thermal,'limits':['No certification of scene, replay, host identity, or overall acceptance.','Window containment uses pre-observation host stamp plus monotonic elapsed time as completion approximation; host time is not independently sampled at completion.','Python monotonic and helper CLOCK_MONOTONIC epochs are not compared; wall/monotonic observation durations must agree within0.25s. Helper timestamps are used only for differences.','CPU nanoseconds must already be Mach-timebase converted by resources_v2. CPU100% means one core; summaries are unweighted interval statistics.','GPU counters and driver memory are systemwide, not process VRAM or measured Metal allocations; raw memory units follow driver field names and are not inferred.','Observed sample peaks may miss intervening peaks; lifecycle footprint peak can predate measurement.','No power or temperature measurement.']}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('observations',type=Path);ap.add_argument('--output',required=True,type=Path);a=ap.parse_args()
 rows=[json.loads(line) for line in a.observations.read_text().splitlines() if line.strip()]
 a.output.write_text(json.dumps(summarize(rows),indent=2,ensure_ascii=False)+'\n')
if __name__=='__main__':main()
