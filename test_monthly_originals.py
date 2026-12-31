import datetime as dt,time,unittest,urllib.parse
from unittest.mock import patch
import collector

UTC=dt.timezone.utc
class MonthlyTests(unittest.TestCase):
 def test_calendar_windows_cover_year_once_including_leap_february(self):
  lo=dt.datetime(2024,1,1,tzinfo=UTC);hi=dt.datetime(2025,1,1,tzinfo=UTC)
  plan=sorted(collector.monthly_original_searches(lo,hi),key=lambda t:t[1])
  self.assertEqual(len(plan),12);self.assertEqual(plan[0][1],lo);self.assertEqual(plan[-1][2],hi)
  self.assertEqual((plan[1][2]-plan[1][1]).days,29)
  self.assertTrue(all(a[2]==b[1] for a,b in zip(plan,plan[1:])))
 def test_current_partial_month_and_empty_window(self):
  lo=dt.datetime(2026,1,1,tzinfo=UTC);end=dt.datetime(2026,3,12,tzinfo=UTC)
  plan=collector.monthly_original_searches(lo,end)
  self.assertEqual(len(plan),3);self.assertEqual(plan[0][2],end)
  self.assertEqual(collector.monthly_original_searches(lo,lo),[])
 def test_empty_and_oversize_pages_count_returned_items(self):
  for count,billable in [(0,1),(20,20),(25,25)]:
   with patch.object(collector,'api',return_value={'tweets':[{'id':i} for i in range(count)]}),patch.object(collector,'KEYS',{'social':'test'}):
    rows,meta=collector.read_original_page('Alice',collector.START,collector.END)
   self.assertEqual(len(rows),min(count,20));self.assertEqual(meta['billableItems'],billable)
 def test_all_months_collected_no_latest_and_january_leader_survives(self):
  requests=[]
  def api(url,key,timeout=14):
   parsed=urllib.parse.urlparse(url);q=urllib.parse.parse_qs(parsed.query)
   if parsed.netloc=='api.x.com':
    lo=collector.parse_date(q['start_time'][0]);hi=collector.parse_date(q['end_time'][0])
    return {'data':[dict(start=(lo+dt.timedelta(hours=i)).isoformat(),tweet_count=2) for i in range(int((hi-lo).total_seconds()/3600))]}
   if parsed.path.startswith('/twitter/user/'):
    return dict(screen_name=parsed.path.rsplit('/',1)[-1],name='Example',created_at='2018-01-13T00:00:00Z',id_str='7')
   query=q['query'][0];lo=int(query.split('since_time:')[1].split()[0]);reply='-filter:replies' not in query
   if not reply:requests.append((lo,q['type'][0]))
   stamp=dt.datetime.fromtimestamp(lo+3600,UTC)
   return {'tweets':[dict(id_str=str(lo*100+i),tweet_created_at=stamp.isoformat(),user={'screen_name':'Example'},full_text='AI coding Python @friend',views_count=100000 if not reply and stamp.month==1 else 100+i,favorite_count=3,in_reply_to_status_id_str='8' if reply else None,in_reply_to_screen_name='friend' if reply else None) for i in range(20)]}
  with patch.object(collector,'KEYS',{'x':'test','social':'test'}),patch.object(collector,'api',side_effect=api),patch.object(collector,'picture',return_value=None),patch.object(collector,'cache_get',return_value=None),patch.object(collector,'cache_save'),patch.object(collector,'portrait_cache',return_value={}):
   job=dict(started=time.monotonic(),events=[]);collector.live('Example',job)
  self.assertNotIn('error',job);r=job['report'];self.assertTrue(r['complete'])
  self.assertEqual(len(requests),12);self.assertTrue(all(kind=='Top' for _,kind in requests))
  self.assertEqual(r['diagnostics']['received']['top'],240)
  self.assertEqual(len(r['creativeCorpus']),240);self.assertEqual(r['top'][0]['date'][:7],'2026-01')
  self.assertEqual(len(r['replyEvidence']),120)
  self.assertTrue(all(w['complete'] for w in r['originalCoverage']['windows']))
  self.assertLessEqual(r['diagnostics']['costEstimate'],.16)
  self.assertEqual(r['originalCoverage']['latestPageLimit'],0)
 def test_full_planned_cost_and_reservation(self):
  from store import RESERVATION
  cost=(240+140+40+36+1)*collector.SOCIAL_ITEM_PRICE+6*collector.X_COUNT_PRICE
  self.assertAlmostEqual(cost,.1514);self.assertLessEqual(cost,RESERVATION)
  self.assertEqual(RESERVATION,collector.MAX_COST)
