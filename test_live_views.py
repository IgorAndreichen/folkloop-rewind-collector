"""The whole collection against a fake provider whose search answers carry no view counters (the situation of 31 Dec 2026)."""
import datetime as dt, re, time, unittest, urllib.parse
from unittest.mock import patch
import collector

HANDLE='iggy'
def tweet(i,when,reply=False,views=None,likes=5,target=None):
 return dict(id_str=str(i),id=i,user=dict(screen_name=HANDLE),tweet_created_at=when.strftime('%Y-%m-%dT%H:%M:%S.000000Z'),full_text='post %d @friend%d'%(i,i%3),favorite_count=likes,reply_count=1,retweet_count=0,quote_count=0,bookmark_count=0,
  views_count=views,in_reply_to_screen_name=target if reply else None,in_reply_to_status_id_str=str(i-1) if reply else None,entities=dict(hashtags=[],user_mentions=[dict(screen_name='friend%d'%(i%3),id_str='%d'%(900+i%3))]))

class FakeProvider:
 def __init__(self,search_views):
  self.search_views=search_views;self.details=0;self.searches=0;self.posts={}
 def __call__(self,url,key,timeout=14):
  u=urllib.parse.urlparse(url);q=urllib.parse.parse_qs(u.query)
  if u.netloc=='api.x.com':
   lo=dt.datetime.fromisoformat(q['start_time'][0].replace('Z','+00:00'));hi=dt.datetime.fromisoformat(q['end_time'][0].replace('Z','+00:00'))
   hours=int((hi-lo).total_seconds()//3600)
   return dict(data=[dict(start=(lo+dt.timedelta(hours=h)).strftime('%Y-%m-%dT%H:%M:%S.000Z'),tweet_count=2) for h in range(hours)],meta={})
  if u.path.startswith('/twitter/tweets/'):
   self.details+=1;tid=u.path.rsplit('/',1)[1];p=self.posts[tid]
   return dict(p,views_count=1000+int(tid)%500)
  if u.path.startswith('/twitter/user/'):
   h=urllib.parse.unquote(u.path.rsplit('/',1)[1])
   return dict(id_str='1',screen_name=h,name=h.title(),created_at='2020-01-01T00:00:00.000000Z',followers_count=10,friends_count=5,statuses_count=100,protected=False,profile_image_url_https=None)
  if u.path=='/twitter/search':
   self.searches+=1;query=q['query'][0]
   since=dt.datetime.fromtimestamp(int(re.search(r'since_time:(\d+)',query).group(1)),dt.timezone.utc);until=dt.datetime.fromtimestamp(int(re.search(r'until_time:(\d+)',query).group(1)),dt.timezone.utc)
   if query.startswith('to:'):return dict(tweets=[])
   reply='filter:replies' in query and '-filter:replies' not in query
   rows=[]
   for n in range(6):
    when=since+(until-since)*(n+1)/8;i=int(when.timestamp())*10+(7 if reply else 0)+n
    row=tweet(i,when,reply=reply,views=None if not self.search_views else 700,likes=3+n,target='friend%d'%(n%3));rows.append(row);self.posts[str(i)]=row
   return dict(tweets=rows)
  raise AssertionError('unexpected provider call '+url)

class LiveViewsTests(unittest.TestCase):
 def run_live(self,provider):
  job=dict(started=time.monotonic(),events=[],done=False);published=[]
  job['_on_publish']=lambda j:published.append(j['report']['ready'][:])
  with patch.object(collector,'api',provider),patch.dict(collector.KEYS,{'social':'k','x':'k'}),patch.object(collector,'cache_get',lambda h:None),patch.object(collector,'cache_save',lambda h,r:None),patch.object(collector,'save_portraits',lambda r:None),patch.object(collector,'portrait_cache',lambda:{}),patch.object(collector,'picture',lambda s:None):
   collector.live(HANDLE,job)
  return job,published
 def test_search_without_counters_is_completed_inside_the_collection(self):
  provider=FakeProvider(search_views=False);job,published=self.run_live(provider)
  self.assertIsNone(job.get('error'));r=job['report']
  self.assertIsNotNone(r['metrics']['views']);self.assertTrue(r['availability']['impressions']);self.assertTrue(r['complete']);self.assertNotIn('warning',job)
  self.assertGreater(provider.details,0);self.assertLessEqual(provider.details,collector.REPAIR_SAMPLE_ORIGINALS+collector.REPAIR_LEADERS+collector.REPAIR_SAMPLE_REPLIES)
  self.assertTrue(r['ready'][1]);self.assertTrue(all(r['ready']));self.assertTrue(any(p['views'] is not None for p in r['top']))
 def test_search_with_counters_makes_no_extra_lookups(self):
  provider=FakeProvider(search_views=True);job,_=self.run_live(provider)
  self.assertEqual(provider.details,0);self.assertTrue(job['report']['complete'])
 def test_the_reach_chapter_waits_for_the_counters_while_the_rest_is_published(self):
  provider=FakeProvider(search_views=False);job,published=self.run_live(provider)
  early=[ready for ready in published if ready[4] and not ready[1]]
  self.assertTrue(early,'chapters other than the reach were published before its counters arrived')

if __name__=='__main__':unittest.main()
