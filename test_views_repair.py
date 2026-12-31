import copy, json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import api.index as service
import collector
from store import SqliteStore

def post(i,likes=10,views=None,source='top',date='2026-12-01'):
 return dict(id=str(1000+i),date=date,views=views,likes=likes,replyCount=1,repostCount=0,quoteCount=0,bookmarkCount=0,text='hello world '+str(i),hashtags=[],target=None,targetId='',source=source,mentions=[])

def saved_report(handle='iggy'):
 corpus=[post(i,likes=10+i) for i in range(6)]
 return dict(profile=dict(handle=handle,name=handle),metrics=dict(posts=744,replies=60000,views=None,sampleViews=None,sampleLikes=100),
  top=copy.deepcopy(corpus[:5]),creativeCorpus=corpus,highlightShowcase=[],rankingCandidates=[],people=[],words=[],interests=[],mentions=[],hours=[0]*24,
  replyEvidence=[dict(id=str(5000+i),date='2026-12-10',target='someone',targetId='1') for i in range(3)],
  availability=dict(counts=True,writing=True,impressions=False,people=True),complete=False,ready=[True]*12,period=dict(fromDate='2026-01-01',toDate='2026-12-30',year=2026),
  diagnostics=dict(errors=[]))

def detail(handle,views):
 def call(url,key,timeout=10):
  tid=url.rsplit('/',1)[1]
  return dict(id_str=tid,user=dict(screen_name=handle),views_count=views.get(tid,None))
 return call

class RepairTests(unittest.TestCase):
 def test_gate(self):
  r=saved_report()
  self.assertTrue(collector.needs_views_repair(r))
  r['metrics']['views']=5;self.assertFalse(collector.needs_views_repair(r))
  r=saved_report();r['creativeCorpus']=[];self.assertFalse(collector.needs_views_repair(r))
  r=saved_report();r['repair']=dict(attempts=2);self.assertFalse(collector.needs_views_repair(r))
  import datetime as dt
  r=saved_report();r['repair']=dict(attempts=1,at=dt.datetime.now(dt.timezone.utc).isoformat());self.assertFalse(collector.needs_views_repair(r))
  r['repair']['at']=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(minutes=6)).isoformat();self.assertTrue(collector.needs_views_repair(r))

 def test_repair_fills_views_and_figures(self):
  r=saved_report();views={str(1000+i):100*(i+1) for i in range(6)};views.update({'5000':50,'5001':150,'5002':100})
  with patch.object(collector,'api',detail('iggy',views)),patch.dict(collector.KEYS,{'social':'k'}):
   billed=collector.repair_missing_views(r,'iggy')
  self.assertEqual(billed,9)
  self.assertEqual([p['views'] for p in r['creativeCorpus']],[100,200,300,400,500,600])
  # 744 originals at the average of the sample + 60000 replies at the average of the reply sample
  self.assertEqual(r['metrics']['views'],round(744*350+60000*100))
  self.assertEqual(r['metrics']['sampleViews'],2100)
  self.assertEqual(r['top'][0]['id'],'1005');self.assertTrue(r['availability']['impressions']);self.assertTrue(r['complete'])
  self.assertEqual(r['repair']['attempts'],1);self.assertFalse(r['repair']['viewsUnavailable']);self.assertEqual(r['repair']['recoveredPosts'],6)
  self.assertFalse(collector.needs_views_repair(r))

 def test_a_post_of_another_account_is_never_used(self):
  r=saved_report()
  with patch.object(collector,'api',detail('someoneelse',{'1000':999})),patch.dict(collector.KEYS,{'social':'k'}):
   collector.repair_missing_views(r,'iggy')
  self.assertTrue(all(p['views'] is None for p in r['creativeCorpus']))
  self.assertIsNone(r['metrics']['views']);self.assertFalse(r['complete']);self.assertTrue(r['repair']['viewsUnavailable'])

 def test_provider_still_without_views_stays_unknown_and_stops_after_two_tries(self):
  r=saved_report()
  with patch.object(collector,'api',detail('iggy',{})),patch.dict(collector.KEYS,{'social':'k'}):
   collector.repair_missing_views(r,'iggy');r['repair']['at']='2020-01-01T00:00:00+00:00'
   self.assertTrue(collector.needs_views_repair(r))
   collector.repair_missing_views(r,'iggy');r['repair']['at']='2020-01-01T00:00:00+00:00'
  self.assertEqual(r['repair']['attempts'],2);self.assertFalse(collector.needs_views_repair(r));self.assertIsNone(r['metrics']['views'])

class RateLimitTests(unittest.TestCase):
 def test_a_per_second_limit_is_waited_out_and_retried(self):
  import io, urllib.error
  calls=[]
  class Reply:
   def __enter__(self):return self
   def __exit__(self,*a):return False
   def read(self,*a):return b'{"ok":true}'
  def opener(req,timeout=0):
   calls.append(1)
   if len(calls)<3:raise urllib.error.HTTPError(req.full_url,429,'Too Many Requests',{},io.BytesIO(b'{"message":"Too many requests per second"}'))
   return Reply()
  with patch.object(collector.urllib.request,'urlopen',opener),patch.object(collector.time,'sleep',lambda s:None):
   self.assertEqual(collector.api('https://example.test/x','k'),{'ok':True})
  self.assertEqual(len(calls),3)
 def test_other_errors_are_not_retried(self):
  import io, urllib.error
  calls=[]
  def opener(req,timeout=0):
   calls.append(1);raise urllib.error.HTTPError(req.full_url,404,'Not Found',{},io.BytesIO(b'{}'))
  with patch.object(collector.urllib.request,'urlopen',opener):
   with self.assertRaises(urllib.error.HTTPError):collector.api('https://example.test/x','k')
  self.assertEqual(len(calls),1)

class ServiceTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.store=SqliteStore(str(Path(self.tmp.name)/'jobs.sqlite'))
  self.env=patch.dict(os.environ,{'REWIND_COLLECTOR_SECRET':'x'*40,'SOCIALDATA_API_KEY':'test','X_BEARER_TOKEN':'test'});self.env.start()
  service.STORE=self.store;self.client=TestClient(service.app)
 def tearDown(self):self.env.stop();self.tmp.cleanup();service.STORE=None
 def post(self,h='iggy',client='a'*64):return self.client.post('/report',json={'handle':h,'client':client},headers={'Authorization':'Bearer '+'x'*40})
 def seed(self,report):
  self.store.claim('iggy','a'*64);self.store.update('iggy',{'done':True,'warning':'Some source data is unavailable.','report':report})
 def test_visit_to_a_saved_report_without_views_completes_it_once(self):
  self.seed(saved_report());views={str(1000+i):100*(i+1) for i in range(6)};views.update({'5000':50,'5001':150,'5002':100})
  with patch.object(collector,'api',detail('iggy',views)):
   first=self.post()
   lines=[json.loads(l) for l in first.text.splitlines() if l.strip()]
  final=lines[-1];self.assertEqual(final['report']['metrics']['views'],round(744*350+60000*100));self.assertTrue(final['report']['complete'])
  stored=self.store.lookup('iggy');self.assertEqual(stored['report']['metrics']['views'],final['report']['metrics']['views']);self.assertNotIn('warning',stored)
  with patch.object(collector,'api',side_effect=AssertionError('no second paid collection')):
   again=self.post();self.assertTrue(again.json()['cached'])
 def test_a_report_that_has_views_is_returned_as_before(self):
  r=saved_report();r['metrics']['views']=123;self.seed(r)
  with patch.object(collector,'api',side_effect=AssertionError('must not collect')):
   self.assertTrue(self.post().json()['cached'])
 def test_an_error_does_not_wipe_what_was_already_saved(self):
  def live(handle,job):
   job['report']=dict(profile=dict(handle=handle),metrics={},ready=[True]+[False]*11);job['_on_publish'](job)
   raise RuntimeError('boom')
  with patch.object(collector,'live',side_effect=live),patch.object(service,'initialize_collector'):
   self.post('newone');
  stored=self.store.lookup('newone');self.assertIn('error',stored);self.assertEqual(stored['report']['profile']['handle'],'newone')

if __name__=='__main__':unittest.main()
