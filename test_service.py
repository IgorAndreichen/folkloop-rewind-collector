import concurrent.futures, json, os, tempfile, unittest
from unittest.mock import patch
from pathlib import Path
from fastapi.testclient import TestClient
import api.index as service
from store import SqliteStore

class RewindTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.store=SqliteStore(str(Path(self.tmp.name)/'jobs.sqlite'))
  self.env=patch.dict(os.environ,{'REWIND_COLLECTOR_SECRET':'x'*40,'SOCIALDATA_API_KEY':'test','X_BEARER_TOKEN':'test'})
  self.env.start();service.STORE=self.store;self.client=TestClient(service.app)
 def tearDown(self):self.env.stop();self.tmp.cleanup();service.STORE=None
 def post(self,h='iggy',client='a'*64):return self.client.post('/report',json={'handle':h,'client':client},headers={'Authorization':'Bearer '+'x'*40})
 def test_atomic_claim_and_cache_bypasses_rate_limit(self):
  with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:results=list(pool.map(lambda _:self.store.claim('iggy','a'*64),range(12)))
  self.assertEqual(sum(r['admitted'] for r in results),1)
  self.assertTrue(self.store.claim('two','a'*64)['admitted']);self.assertTrue(self.store.claim('three','a'*64)['admitted'])
  self.assertEqual(self.store.claim('four','a'*64)['status'],'rate-limited')
  self.store.update('iggy',{'done':True,'report':{'profile':{'handle':'iggy'}}})
  self.assertEqual(self.store.claim('iggy','b'*64)['status'],'done')
 def test_global_capacity_atomic(self):
  with self.store.connect() as db:
   db.executemany('INSERT INTO jobs VALUES(?,?,?,?,?)',[(f'h{i}','a'*64,0,'done','{}') for i in range(499)])
   db.execute('UPDATE budget SET admitted=499 WHERE id=1')
  with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda h:self.store.claim(h,'b'*64),['lastone','lasttwo']))
  self.assertEqual(sum(r['admitted'] for r in results),1)
 def test_unauthorized_never_collects(self):
  with patch.object(service.collector,'live') as call:
   self.assertEqual(self.client.post('/report',json={'handle':'iggy','client':'a'*64}).status_code,401);call.assert_not_called()
 def test_stream_cache_and_failure_never_paid_twice(self):
  def collect(h,j):
   j['report']={'profile':{'handle':h},'ready':[True]+[False]*11};j['_on_publish'](j)
   j['report']['complete']=True;j['done']=True
  with patch.object(service.collector,'live',side_effect=collect) as call:
   response=self.post();self.assertEqual(response.status_code,200)
   states=[json.loads(x) for x in response.text.splitlines()];self.assertFalse(states[0]['done']);self.assertTrue(states[-1]['done'])
   cached=self.post().json();self.assertTrue(cached['cached']);self.assertEqual(call.call_count,1)
  self.store.claim('failed','a'*64);self.store.update('failed',{'error':'Provider unavailable'})
  with patch.object(service.collector,'live') as call:self.assertTrue(self.post('failed').json()['cached']);call.assert_not_called()
 def test_server_evidence_does_not_leak(self):
  r=service.public_state({'report':{'diagnostics':{'key':'private'},'replyEvidence':[1],'people':[{'handle':'a','incomingReplyIds':['123'],'avatar':None}],'creativeCorpus':[{'id':'1','text':'not needed','views':1}]}})['report']
  self.assertNotIn('diagnostics',r);self.assertNotIn('replyEvidence',r);self.assertNotIn('incomingReplyIds',r['people'][0]);self.assertNotIn('text',r['creativeCorpus'][0])
 def test_database_failure_fails_closed(self):
  with patch.object(self.store,'claim',side_effect=RuntimeError()),patch.object(service.collector,'live') as call:
   self.assertEqual(self.post().status_code,503);call.assert_not_called()

class CollectorTests(unittest.TestCase):
 def test_real_pipeline_with_mocked_providers(self):
  import datetime as dt,urllib.parse,time
  import collector
  def api(url,key,timeout=14):
   parsed=urllib.parse.urlparse(url);q=urllib.parse.parse_qs(parsed.query)
   if parsed.netloc=='api.x.com':
    lo=collector.parse_date(q['start_time'][0]);hi=collector.parse_date(q['end_time'][0])
    return {'data':[dict(start=(lo+dt.timedelta(hours=i)).isoformat(),tweet_count=2) for i in range(int((hi-lo).total_seconds()/3600))]}
   if parsed.path.startswith('/twitter/user/'):return dict(screen_name=parsed.path.rsplit('/',1)[-1],name='Example',created_at='2018-01-13T00:00:00Z',id_str='7')
   if parsed.path=='/twitter/search':
    query=q['query'][0];lo=int(query.split('since_time:')[1].split()[0]);reply='-filter:replies' not in query
    return {'tweets':[dict(id_str=str(lo+i),tweet_created_at=dt.datetime.fromtimestamp(lo+3600,dt.timezone.utc).isoformat(),user={'screen_name':'Example'},full_text='AI coding Python @friend',views_count=100+i,favorite_count=3,in_reply_to_status_id_str='8' if reply else None,in_reply_to_screen_name='friend' if reply else None) for i in range(2)]}
   raise AssertionError('Unexpected provider endpoint')
  stages=[]
  with patch.object(collector,'KEYS',{'x':'test','social':'test'}),patch.object(collector,'api',side_effect=api),patch.object(collector,'picture',return_value=None),patch.object(collector,'cache_get',return_value=None),patch.object(collector,'cache_save'),patch.object(collector,'portrait_cache',return_value={}):
   job=dict(started=time.monotonic(),events=[],_on_publish=lambda j:stages.append(j['report']['ready'].copy()))
   collector.live('Example',job)
   self.assertNotIn('error',job);self.assertTrue(job['done']);self.assertTrue(job['report']['complete']);self.assertTrue(stages[0][0]);self.assertFalse(stages[0][1]);self.assertLessEqual(job['report']['diagnostics']['costEstimate'],.115)
 def test_missing_zero_and_budget_boundaries(self):
  import collector
  self.assertIsNone(collector.nonnegative(None));self.assertEqual(collector.nonnegative(0),0)
  self.assertLessEqual(sum(collector.COUNT_SAMPLES.values())*collector.X_COUNT_PRICE+collector.MAX_SOCIAL_ITEMS*collector.SOCIAL_ITEM_PRICE,collector.MAX_COST)

if __name__=='__main__':unittest.main()
