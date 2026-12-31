from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
import report_analysis
import creative_analysis
import hashlib,tempfile,json,urllib.request,urllib.parse,urllib.error,datetime as dt,time,threading,secrets,re,base64,collections,concurrent.futures,os,subprocess
ROOT=Path(__file__).parent;DATA=ROOT.parent;PORT=8794;TOKEN=secrets.token_urlsafe(24);JOBS={};KEYS={};LOCK=threading.Lock()
YEAR=2026
START=dt.datetime(YEAR,1,1,tzinfo=dt.timezone.utc)
END=min(dt.datetime(YEAR+1,1,1,tzinfo=dt.timezone.utc),dt.datetime.now(dt.timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0))
TOTAL=(END-START).days
def period():return dict(fromDate=START.date().isoformat(),toDate=(END-dt.timedelta(days=1)).date().isoformat(),year=YEAR)
CACHE_VERSION='live-v2'
CACHE=Path(os.environ.get('REWIND_DATA_DIR','/tmp/rewind-cache'))
def portrait_cache():
 try:return json.loads((ROOT/'profile-portrait-cache.json').read_text())
 except (OSError,ValueError):return {}

def save_portraits(report):
 portraits=portrait_cache()
 for person in [report.get('profile',{}),*report.get('people',[])]:
  if person.get('handle') and person.get('avatar'):
   portraits[person['handle'].lower()]={k:person.get(k) for k in ['handle','avatar','displayName','name','profileId','avatarSource','nameObservedAt']}
 tmp=ROOT/'profile-portrait-cache.tmp';tmp.write_text(json.dumps(portraits));os.replace(tmp,ROOT/'profile-portrait-cache.json')

def cache_path(handle):
 key=hashlib.sha256((CACHE_VERSION+'|'+handle.lower()+'|2026').encode()).hexdigest()
 return CACHE/(key+'.json')
def cache_get(handle):
 try:
  data=json.loads(cache_path(handle).read_text())
  if data['version']!=CACHE_VERSION or data['report'].get('source')!='live' or not all(data['report'].get('ready',[])) or not data['report'].get('ready') or data['report'].get('complete') is not True:return None
  report=data['report']
  if report.get('writing',{}).get('version')!=report_analysis.VERSION:
   enrich(report)
   tmp=cache_path(handle).with_suffix('.analysis.tmp');tmp.write_text(json.dumps(data));os.replace(tmp,cache_path(handle))
  return data
 except (OSError,ValueError,KeyError,TypeError):return None
def cache_save(handle,report):
 if report.get('source')!='live' or report.get('complete') is not True or len(report.get('ready',[]))!=12 or not all(report['ready']):return
 save_portraits(report)
 payload=dict(version=CACHE_VERSION,handle=handle.lower(),savedAt=dt.datetime.now(dt.timezone.utc).isoformat(),report=report)
 temp=CACHE/(secrets.token_hex(12)+'.tmp')
 temp.write_text(json.dumps(payload));os.replace(temp,cache_path(handle))
def api(url,key,timeout=14):
 # SocialData answers 429 "Too many requests per second" (not billed) when several requests arrive together; wait briefly and ask again.
 for attempt in range(5):
  req=urllib.request.Request(url,headers={'Authorization':'Bearer '+key,'Accept':'application/json'})
  try:
   with urllib.request.urlopen(req,timeout=timeout) as r:return json.load(r)
  except urllib.error.HTTPError as e:
   if e.code!=429 or attempt==4:raise
   time.sleep(0.4*(attempt+1)+secrets.randbelow(300)/1000)
def picture(src):
 if not src:return None
 if not src.startswith('https://pbs.twimg.com/'):return None
 try:
  req=urllib.request.Request(src.replace('_normal.','_200x200.'),headers={'User-Agent':'Folkloop-Rewind/0.1 (+https://folkloop.app)','Accept':'image/*'})
  with urllib.request.urlopen(req,timeout=5) as r:
   content_type=r.headers.get_content_type();b=r.read(400001)
   if not content_type.startswith('image/') or not b or len(b)>400000:return None
   return 'data:'+content_type+';base64,'+base64.b64encode(b).decode()
 except Exception:return None
def enrich(report,posts=None):
 if posts is None:
  posts=report.get('top',[])
  if report.get('source')=='saved-demo' and report.get('profile',{}).get('handle','').lower()=='ukrainianvapem1':
   try:
    raw=json.loads((DATA/'Rewind-UkrainianVapeM1-2026-monthly.json').read_text())['posts']
    posts=[dict(id=k,date=v[0],views=v[1],likes=v[2],text=v[3]) for k,v in raw.items()]
   except (OSError,ValueError,KeyError,IndexError,TypeError):pass
 return report_analysis.analyze(report,posts)

def retain_known_posts(posts,previous,handle):
 """Retain observed leaders across refreshes, without transferring another account's posts."""
 if previous.get('profile',{}).get('handle','').lower()!=handle.lower():return
 for field in ['creativeCorpus','highlightShowcase','top']:
  for p in previous.get(field,[]):
   if not p.get('id') or not p.get('text') or not str(p.get('date','')).startswith(str(YEAR)) or p.get('target'):continue
   if p['id'] not in posts:
    retained=dict(p);retained['counterObservedAt']=p.get('counterObservedAt') or previous.get('collectedAt');posts[p['id']]=retained
def saved():
 d=json.loads((DATA/'Folkloop-Rewind-wide-data.json').read_text());d.update(source='saved-demo',period=dict(fromDate='2026-01-01',toDate='2026-12-16',year=2026));d['metrics']=dict(views=1773636,posts=766,replies=84118,sampleLikes=18701,sampleViews=303057)
 posts=json.loads((DATA/'Rewind-UkrainianVapeM1-2026-monthly.json').read_text())['posts']
 stop=set('this with that what your just from more about like some already when where still into than actually back even will after they another have around need there here everything keep through before every much most same right them been https'.split())
 wc=collections.Counter(w for p in posts.values() for w in re.findall('[a-z]{4,}',re.sub('https?://\\S+|@\\w+','',p[3].lower())) if w not in stop)
 d['words']=[w for w,n in wc.most_common(6)]
 return enrich(d)
def initial(profile):
 return dict(profile=profile,people=[],top=[],mentions=[],hours=[0]*24,words=[],ready=[True]+[False]*11,metrics=dict(views=None,posts=None,replies=None,sampleLikes=None,sampleViews=None))
def publish(job,report,stage):
 report['ready'][11]=False
 job['report']=json.loads(json.dumps(report))
 job['events'].append(dict(stage=stage,seconds=round(time.monotonic()-job['started'],3),ready=list(report['ready'])))
 if job.get('_on_publish'):job['_on_publish'](job)
def simulate(job,delays):
 data=saved();data['ready']=[True]*12
 partial=initial(data['profile']);partial.update(source='saved-demo',period=data['period'])
 for stage,delay in zip(['profile','counts','top','ordinary','replies','complete'],delays):
  time.sleep(delay)
  if stage=='counts':
   partial['metrics'].update(posts=data['metrics']['posts'],replies=data['metrics']['replies']);partial['hours']=data['hours'];partial['ready'][2]=partial['ready'][3]=True
  if stage in ['top','ordinary']:
   for k in ['top','mentions','words','interests','emoji','identity','conversationStyle','writing']:partial[k]=data[k]
   for i in [4,5,6,7,9,10]:partial['ready'][i]=True
  if stage=='replies':
   partial['people']=data['people'];partial['metrics']=data['metrics'];partial['ready'][1]=partial['ready'][8]=True
  if stage=='complete':
   job['report']=data;job['done']=True;job['events'].append(dict(stage=stage,seconds=round(time.monotonic()-job['started'],3),ready=[True]*12))
  else:publish(job,partial,stage)
# Costs are planned from published tariffs; they are not a provider invoice.
X_COUNT_PRICE=.01
SOCIAL_ITEM_PRICE=.0002
MAX_COST=.16
MAX_SOCIAL_ITEMS=500
COUNT_SAMPLES={'posts':3,'replies':3}
SOCIAL_PAGE_RESERVE=20
DEADLINE_SECONDS=170

def monthly_original_searches(start,end):
 """One Top page per calendar month, clipped to the requested year/window."""
 result=[];lo=start
 while lo<end:
  following=lo.replace(year=lo.year+1,month=1,day=1) if lo.month==12 else lo.replace(month=lo.month+1,day=1)
  hi=min(following,end);result.append(('top',lo,hi));lo=hi
 return list(reversed(result))

def read_original_page(handle,lo,hi):
 query=f'from:{handle} -filter:retweets -filter:replies since_time:{int(lo.timestamp())} until_time:{int(hi.timestamp())}'
 data=api('https://api.socialdata.tools/twitter/search?'+urllib.parse.urlencode(dict(query=query,type='Top')),KEYS['social'],timeout=18)
 if not isinstance(data.get('tweets'),list):raise ValueError('Provider returned no usable search response')
 rows=data['tweets']
 return rows[:SOCIAL_PAGE_RESERVE],dict(billableItems=max(1,len(rows)),received=len(rows),retainedLimit=SOCIAL_PAGE_RESERVE)

def nonnegative(value):
 if isinstance(value,bool):return None
 try:
  value=int(value)
  return value if value>=0 else None
 except (ValueError,TypeError):return None

def parse_date(value):
 if not value:return None
 try:return dt.datetime.fromisoformat(str(value).replace('Z','+00:00')).astimezone(dt.timezone.utc)
 except ValueError:
  try:
   from email.utils import parsedate_to_datetime
   return parsedate_to_datetime(str(value)).astimezone(dt.timezone.utc)
  except (ValueError,TypeError):return None

def normalize_post(p,handle,kind,lo,hi):
 uid=str(p.get('id_str') or p.get('id') or '')
 if not uid.isdigit():return None
 author=p.get('user') or {};author_handle=author.get('screen_name') or author.get('userName')
 if not author_handle or author_handle.lower()!=handle.lower() or p.get('retweeted_status'):return None
 timestamp=parse_date(p.get('tweet_created_at') or p.get('created_at'))
 if not timestamp:timestamp=dt.datetime.fromtimestamp(((int(uid)>>22)+1288834974657)/1000,dt.timezone.utc)
 if not lo<=timestamp<hi:return None
 reply=bool(p.get('in_reply_to_status_id_str') or p.get('in_reply_to_status_id') or p.get('in_reply_to_screen_name'))
 if reply!=(kind=='replies'):return None
 return dict(id=uid,date=timestamp.date().isoformat(),views=nonnegative(p.get('views_count')),likes=nonnegative(p.get('favorite_count')),replyCount=nonnegative(p.get('reply_count')),repostCount=nonnegative(p.get('retweet_count')),quoteCount=nonnegative(p.get('quote_count')),bookmarkCount=nonnegative(p.get('bookmark_count')),hashtags=[h.get('text') for h in (p.get('entities') or {}).get('hashtags',[]) if isinstance(h.get('text'),str)],text=p.get('full_text') or p.get('text') or '',target=p.get('in_reply_to_screen_name'),targetId=str(p.get('in_reply_to_user_id_str') or p.get('in_reply_to_user_id') or ''),source=kind,mentions=[dict(handle=m.get('screen_name'),id=str(m.get('id_str') or m.get('id') or '')) for m in (p.get('entities') or {}).get('user_mentions',[]) if m.get('screen_name')])

def interaction_people(posts,replies,owner,limit=36):
 # Each original contributes at most one mention per recipient; replies are distinct IDs.
 contacts=collections.Counter(p['target'].lower() for p in replies.values() if p.get('target') and p['target'].lower()!=owner.lower())
 mentions=collections.Counter(h for p in posts.values() for h in {h.lower() for h in re.findall(r'@([a-zA-Z0-9_]+)',p['text'])} if h!=owner.lower())
 people=[dict(handle=h,kind='Replied to' if contacts[h] else 'Mentioned',repliesWrittenTo=contacts[h],mentionPostCount=mentions[h],replyPostIds=[p['id'] for p in replies.values() if p.get('id') and (p.get('target') or '').lower()==h],mentionPostIds=[p['id'] for p in posts.values() if p.get('id') and h in {m.lower() for m in re.findall(r'@([a-zA-Z0-9_]+)',p['text'])}],observedInteractions=contacts[h],rankingScore=contacts[h],avatar=None) for h in contacts.keys()]
 people.sort(key=lambda p:(-p['repliesWrittenTo'],p['handle']))
 for i,p in enumerate(people):p.update(rank=1+sum(q['repliesWrittenTo']>p['repliesWrittenTo'] for q in people),ring=1 if i<5 else 2 if i<17 else 3)
 return people if limit is None else people[:limit]

def reciprocity_key(person):
 return (person.get('mutualScore') or 0,person.get('mutualMonths') or 0,(person.get('repliesWrittenTo') or 0)+(person.get('repliesReceived') or 0),person.get('repliesWrittenTo') or 0)

def apply_reciprocity(people,incoming,outgoing,middle):
 midpoint=middle.date().isoformat()
 for person in people:
  h=person['handle'].lower();received=[p for p in incoming if p['author'].lower()==h]
  sent=[p for p in outgoing if (p.get('target') or '').lower()==h]
  incoming_months={p['date']>=midpoint for p in received};outgoing_months={p['date']>=midpoint for p in sent}
  person.update(repliesReceived=len(received) if received else None,incomingReplyIds=[p['id'] for p in received],mutualScore=min(person['repliesWrittenTo'],len(received)) if received else None,mutualMonths=len(incoming_months&outgoing_months),reciprocityStatus='confirmed' if received else 'not-observed')
 people.sort(key=lambda p:tuple(-x for x in reciprocity_key(p))+(p['handle'],))
 for i,person in enumerate(people):person.update(rank=1+sum(reciprocity_key(other)>reciprocity_key(person) for other in people),ring=1 if i<5 else 2 if i<17 else 3)
 return people

def read_incoming_replies(owner,owner_id,end,deadline,candidates):
 middle=recent_reply_start(end,1);start=recent_reply_start(end,2);evidence={};billed=0;errors=[];windows=[]
 def page(window):
  lo,hi=window
  if time.monotonic()>deadline-20:raise ValueError('Incoming replies reached time limit')
  query=f'to:{owner} filter:replies -filter:retweets since_time:{int(lo.timestamp())} until_time:{int(hi.timestamp())}'
  data=api('https://api.socialdata.tools/twitter/search?'+urllib.parse.urlencode(dict(query=query,type='Latest')),KEYS['social'],timeout=18)
  if not isinstance(data.get('tweets'),list):raise ValueError('Unusable incoming reply page')
  return data
 candidate_handles={p['handle'].lower() for p in candidates}
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
  tasks={pool.submit(page,w):w for w in [(start,middle),(middle,end)]}
  for future in concurrent.futures.as_completed(tasks):
   lo,hi=tasks[future]
   try:
    data=future.result();rows=data['tweets'];billed+=max(1,len(rows));valid=0
    for row in rows:
     author=(row.get('user') or {}).get('screen_name');uid=str(row.get('id_str') or row.get('id') or '')
     target=row.get('in_reply_to_screen_name');target_id=str(row.get('in_reply_to_user_id_str') or row.get('in_reply_to_user_id') or '')
     stamp=parse_date(row.get('tweet_created_at') or row.get('created_at'))
     if not author or author.lower() not in candidate_handles or author.lower()==owner.lower() or not uid.isdigit() or row.get('retweeted_status'):continue
     if not ((target or '').lower()==owner.lower() or owner_id and target_id==owner_id):continue
     if not stamp or not lo<=stamp<hi:continue
     evidence[uid]=dict(id=uid,date=stamp.date().isoformat(),author=author.lower(),target=owner.lower());valid+=1
    windows.append(dict(fromDate=lo.date().isoformat(),toDate=(hi-dt.timedelta(days=1)).date().isoformat(),returned=len(rows),matchedCandidates=valid,moreAvailable=bool(data.get('next_cursor'))))
   except Exception as exc:errors.append('HTTP '+str(exc.code) if hasattr(exc,'code') else str(exc)[:100])
 return list(evidence.values()),dict(billableItems=billed,errors=errors,windows=windows,coverage='sample-only',zeroMeans='not-observed-not-absence')

def resolve_people(people,ids,budget_items,deadline):
 # Reserve one billable profile for every requested handle before launching requests.
 selected=[p for p in people if not p.get('avatar') or not p.get('displayName')][:max(0,budget_items)]
 errors=[];billed=0
 def fetch(person):
  h=person['handle'];u=api('https://api.socialdata.tools/twitter/user/'+urllib.parse.quote(h),KEYS['social'],timeout=10)
  if (u.get('screen_name') or '').lower()!=h.lower():raise ValueError('Profile identity could not be verified')
  return u
 with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
  jobs={pool.submit(fetch,p):p for p in selected if time.monotonic()<deadline-15}
  for f in concurrent.futures.as_completed(jobs):
   person=jobs[f]
   try:
    u=f.result();billed+=1
    person['displayName']=u.get('name') if isinstance(u.get('name'),str) else None
    person['nameObservedAt']=dt.datetime.now(dt.timezone.utc).isoformat()
    person['avatarSource']=u.get('profile_image_url_https')
    person['profileId']=str(u.get('id_str') or u.get('id') or '')
    person['photoStatus']='loading'
   except Exception as exc:
    reason='profile-unavailable'
    if isinstance(exc,urllib.error.HTTPError):
     try:
      detail=json.loads(exc.read(2048)).get('message','').lower()
      if 'suspend' in detail:reason='suspended'
      elif 'not found' in detail:reason='not-found'
     except (ValueError,AttributeError):pass
    person['photoStatus']=reason;errors.append(person['handle'])
  images={pool.submit(picture,p.get('avatarSource')):p for p in selected if p.get('photoStatus')=='loading'}
  for f in concurrent.futures.as_completed(images):
   p=images[f];p['avatar']=f.result();p['photoStatus']='ready' if p['avatar'] else 'image-unavailable'
 for p in people:
  if not p.get('avatar') and not p.get('photoStatus'):p['photoStatus']='budget-or-time-limit'
 return billed,errors

def recent_reply_start(end,months=2):
 # Two calendar months, rather than an arbitrary 60-day approximation.
 import calendar
 month_index=end.year*12+end.month-1-months
 year,month=divmod(month_index,12);month+=1
 return end.replace(year=year,month=month,day=min(end.day,calendar.monthrange(year,month)[1]))

def read_recent_replies(handle,lo,hi,deadline,limit=120):
 rows=[];cursor=None;seen_cursors=set();pages=0;error=None
 q=f'from:{handle} -filter:retweets filter:replies since_time:{int(lo.timestamp())} until_time:{int(hi.timestamp())}'
 while pages<6 and len(rows)<limit:
  if time.monotonic()>deadline-20:error='Reply collection reached its time limit';break
  args=dict(query=q,type='Latest')
  if cursor:args['cursor']=cursor
  try:
   data=api('https://api.socialdata.tools/twitter/search?'+urllib.parse.urlencode(args),KEYS['social'],timeout=18)
   page=data.get('tweets')
   if not isinstance(page,list):raise ValueError('Unusable reply page')
  except Exception as exc:
   error='HTTP '+str(exc.code) if hasattr(exc,'code') else str(exc)[:100];break
  rows.extend(page);pages+=1
  next_cursor=data.get('next_cursor')
  if not next_cursor or not page:break
  if next_cursor in seen_cursors:error='Provider repeated a reply cursor';break
  seen_cursors.add(next_cursor);cursor=next_cursor
 return rows,dict(pages=pages,error=error,limit=limit,order='Latest',fromDate=lo.date().isoformat(),toDate=(hi-dt.timedelta(days=1)).date().isoformat())

def stratified_reply_plan(end):
 middle=recent_reply_start(end,1);old=recent_reply_start(end,2);plan=[]
 for label,lo,hi,quotas in [('previous-month',old,middle,[18,18]),('recent-month',middle,end,[17,17,17,17,16])]:
  for i,quota in enumerate(quotas):
   a=lo+(hi-lo)*i/len(quotas);b=lo+(hi-lo)*(i+1)/len(quotas)
   plan.append(dict(month=label,lo=a,hi=b,quota=quota))
 return plan

def read_stratified_replies(handle,end,deadline):
 plan=stratified_reply_plan(end);selected=[];billable=0;errors=[];windows=[]
 def page(window):
  if time.monotonic()>deadline-20:raise ValueError('Reply sample reached its time limit')
  q=f'from:{handle} -filter:retweets filter:replies since_time:{int(window["lo"].timestamp())} until_time:{int(window["hi"].timestamp())}'
  data=api('https://api.socialdata.tools/twitter/search?'+urllib.parse.urlencode(dict(query=q,type='Latest')),KEYS['social'],timeout=18)
  if not isinstance(data.get('tweets'),list):raise ValueError('Unusable reply window')
  return data['tweets']
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
  futures={pool.submit(page,w):w for w in plan}
  results={}
  for future in concurrent.futures.as_completed(futures):
   w=futures[future]
   try:results[w['lo']]=future.result()
   except Exception as exc:
    results[w['lo']]=[];errors.append('HTTP '+str(exc.code) if hasattr(exc,'code') else str(exc)[:100])
  seen=set()
  for w in plan:
   raw=results[w['lo']];billable+=max(1,len(raw));valid=[]
   for row in raw:
    parsed=normalize_post(row,handle,'replies',w['lo'],w['hi'])
    if parsed and parsed['id'] not in seen:valid.append(row);seen.add(parsed['id'])
   n=min(w['quota'],len(valid))
   # Spread retained records across the returned page, without padding missing data.
   chosen=[valid[min(len(valid)-1,int((i+.5)*len(valid)/n))] for i in range(n)] if n else []
   selected.extend(chosen)
   windows.append(dict(month=w['month'],start=w['lo'].isoformat(),endExclusive=w['hi'].isoformat(),quota=w['quota'],received=len(raw),selected=len(chosen)))
 allocations={m:sum(w['selected'] for w in windows if w['month']==m) for m in ['recent-month','previous-month']}
 return selected,dict(pages=len(plan),error='; '.join(errors) or None,limit=120,order='stratified-70-30',billableItems=billable,windows=windows,allocation=allocations,fromDate=recent_reply_start(end).date().isoformat(),toDate=(end-dt.timedelta(days=1)).date().isoformat())

# --- Missing view counters -------------------------------------------------------------------------------------------------------------------
# Cause found on 31 Dec 2026: the provider's SEARCH answer intermittently carries `views_count: null` on every row (the same query returns the counters a few
# seconds later), while the single-post endpoint returns them reliably. A collection that hit such a moment had posts, likes and replies but no views,
# and was then kept like that: every impression figure stayed "N/A" for every visitor. The counters are now taken from single-post lookups
# (one billable item each; paced, because the provider refuses bursts) for a sample of the originals, the strongest ones and a reply sample.
# During a collection the lookups start as soon as the searches are done and run beside the remaining steps, so the report keeps flowing.
REPAIR_VERSION='views-v4'
REPAIR_MAX_ATTEMPTS=2
REPAIR_RETRY_SECONDS=300
REPAIR_SAMPLE_ORIGINALS=60
REPAIR_LEADERS=10
REPAIR_SAMPLE_REPLIES=24
def needs_views_repair(report,now=None):
 """True when the saved report has posts but no view counters, and a repair may still be tried."""
 if not isinstance(report,dict) or not report.get('creativeCorpus'):return False
 if (report.get('metrics') or {}).get('views') is not None:return False
 repair=report.get('repair') or {}
 if repair.get('attempts',0)>=REPAIR_MAX_ATTEMPTS:return False
 last=parse_date(repair.get('at'))
 return not (last and ((now or dt.datetime.now(dt.timezone.utc))-last).total_seconds()<REPAIR_RETRY_SECONDS)

def stride_sample(items,limit):
 if len(items)<=limit:return list(items)
 return [items[int(i*len(items)/limit)] for i in range(limit)]

def plan_view_fetches(posts,replies):
 """Which single-post lookups to make: the strongest posts (by likes), an even sample of the originals and an even sample of the replies."""
 candidates=sorted([p for p in posts if p.get('views') is None and str(p.get('id','')).isdigit()],key=lambda p:(p.get('date') or '',p['id']))
 sample=stride_sample(candidates,REPAIR_SAMPLE_ORIGINALS);sample_ids={p['id'] for p in sample}
 leaders=[p for p in sorted(candidates,key=lambda p:-(p.get('likes') or 0)) if p['id'] not in sample_ids][:REPAIR_LEADERS]
 replies=stride_sample([r for r in replies if str(r.get('id','')).isdigit()],REPAIR_SAMPLE_REPLIES)
 wanted=[('post',p['id']) for p in leaders]+[('post',p['id']) for p in sample]+[('reply',r['id']) for r in replies]
 return wanted,sample_ids

def fetch_views(handle,wanted,deadline,workers=2):
 """Single-post lookups, two at a time. Returns ({(kind,id):views},billed,failed). A post of another account is never used."""
 def fetch(item):
  kind,tid=item
  if time.monotonic()>deadline-5:raise TimeoutError('view lookup deadline')
  d=api('https://api.socialdata.tools/twitter/tweets/'+urllib.parse.quote(str(tid)),KEYS['social'],timeout=10)
  author=((d.get('user') or {}).get('screen_name') or '').lower()
  if str(d.get('id_str') or d.get('id') or '')!=str(tid) or author!=handle.lower():raise ValueError('Post identity could not be verified')
  return item,nonnegative(d.get('views_count'))
 views={};billed=0;failed=0
 with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
  for future in concurrent.futures.as_completed([pool.submit(fetch,i) for i in wanted]):
   try:
    item,value=future.result();billed+=1
    if value is not None:views[item]=value
   except Exception:failed+=1
 return views,billed,failed

def model_views(metrics,posts,replies,sample_ids=None):
 """The annual impressions model of the report: originals at the average of the sampled originals, replies at the average of the sampled replies."""
 normal=[p for p in posts if (p.get('id') in sample_ids if sample_ids else p.get('source','top')=='top') and p.get('views') is not None] or [p for p in posts if p.get('source','top')=='top' and p.get('views') is not None]
 sampled=[r for r in replies if r.get('views') is not None]
 pc,rc=metrics.get('posts'),metrics.get('replies')
 if pc is not None and rc is not None and normal and sampled:
  return round(pc*sum(p['views'] for p in normal)/len(normal)+rc*sum(p['views'] for p in sampled)/len(sampled))
 return None

def repair_missing_views(report,handle,deadline=None):
 """Repair a SAVED report: fill in the counters it lacks from single-post lookups and rebuild the figures that depend on them. Returns the billable items."""
 deadline=deadline or time.monotonic()+150
 corpus=report.get('creativeCorpus') or [];by_id={p['id']:p for p in corpus if p.get('id')}
 wanted,sample_ids=plan_view_fetches(corpus,report.get('replyEvidence') or [])
 views,billed,failed=fetch_views(handle,wanted,deadline)
 for (kind,tid),value in views.items():
  if kind=='post' and tid in by_id:by_id[tid]['views']=value
 reply_samples=[dict(id=t,views=v) for (k,t),v in views.items() if k=='reply']
 metrics=report.setdefault('metrics',{})
 if any(p.get('views') is not None for p in corpus):metrics['sampleViews']=sum(p['views'] for p in corpus if p.get('views') is not None)
 total=model_views(metrics,corpus,reply_samples,sample_ids)
 if total is not None:metrics['views']=total
 if any(p.get('views') is not None for p in corpus):
  for p in report.get('rankingCandidates') or []:
   if p.get('id') in by_id and by_id[p['id']].get('views') is not None:p['views']=by_id[p['id']]['views']
  report['top']=sorted(corpus,key=lambda p:p['views'] if p.get('views') is not None else -1,reverse=True)[:5]
  enrich(report,list(corpus))
  report['creativeFeatures']=creative_analysis.analyze(corpus)
  report['highlightShowcase']=creative_analysis.showcase(corpus,report['creativeFeatures'])
 avail=report.setdefault('availability',{})
 avail['impressions']=metrics.get('views') is not None
 diagnostics=report.get('diagnostics') or {}
 count_search_errors=any(e.get('source') in ['count','search'] for e in diagnostics.get('errors',[]) if isinstance(e,dict))
 report['complete']=bool(avail.get('counts')) and bool(avail.get('writing')) and metrics.get('views') is not None and not count_search_errors
 repair=report.get('repair') or {}
 report['repair']=dict(version=REPAIR_VERSION,attempts=repair.get('attempts',0)+1,at=dt.datetime.now(dt.timezone.utc).isoformat(),billedItems=billed,failedItems=failed,recoveredPosts=sum(1 for k in views if k[0]=='post'),recoveredReplies=len(reply_samples),viewsUnavailable=metrics.get('views') is None)
 return billed

def live(handle,job):
 try:
  if not KEYS.get('x') or not KEYS.get('social'):raise ValueError('Saved provider keys are missing. The existing demo is available under Prototype timing test.')
  job['progress']='Reading your public profile…'
  u=api('https://api.socialdata.tools/twitter/user/'+urllib.parse.quote(handle),KEYS['social'])
  if u.get('protected'):raise ValueError('This account is private. Public writing cannot be collected.')
  joined=parse_date(u.get('created_at'))
  profile=dict(profileId=str(u.get('id_str') or u.get('id') or ''),handle=u['screen_name'],name=u.get('name') or u['screen_name'],followers=nonnegative(u.get('followers_count')),following=nonnegative(u.get('friends_count')),allPosts=nonnegative(u.get('statuses_count')),joined=joined.date().isoformat() if joined else None,avatar=None)
  previous=cache_get(handle)
  previous_report=previous['report'] if previous else {}
  profile['avatar']=previous_report.get('profile',{}).get('avatar') or portrait_cache().get(handle.lower(),{}).get('avatar')
  partial=initial(profile)
  partial.update(source='live',period=period(),collectedAt=dt.datetime.now(dt.timezone.utc).isoformat())
  publish(job,partial,'profile')
  errors=[];units=1;count_calls=0;counts=[];posts={};replyrows={};raw_profile_ids={};avatar_sources={};received={};completed=set()
  max_social=(MAX_COST-sum(COUNT_SAMPLES.values())*X_COUNT_PRICE)/SOCIAL_ITEM_PRICE
  tasks=[]
  for kind,n in COUNT_SAMPLES.items():
   edges=[round(TOTAL*i/n) for i in range(n+1)]
   for a,b in zip(edges,edges[1:]):
    days=min(30,b-a);lo=START+dt.timedelta(days=a+(b-a-days)//2);hi=lo+dt.timedelta(days=days)
    tasks.append((kind,lo,hi,b-a,days))
  def count_task(t):
   kind,lo,hi,weight,days=t
   query='from:'+handle+' -is:retweet '+('is:reply' if kind=='replies' else '-is:reply')
   args=dict(query=query,granularity='hour',start_time=lo.isoformat().replace('+00:00','Z'),end_time=hi.isoformat().replace('+00:00','Z'))
   x=api('https://api.x.com/2/tweets/counts/all?'+urllib.parse.urlencode(args),KEYS['x'],timeout=18)
   if x.get('errors') or x.get('meta',{}).get('next_token'):raise ValueError('Incomplete official count response')
   rows=x.get('data',[]);expected={lo+dt.timedelta(hours=i) for i in range(days*24)}
   actual={parse_date(r.get('start')) for r in rows}
   numbers=[r.get('tweet_count',r.get('post_count')) for r in rows]
   if len(rows)!=len(expected) or actual!=expected or any(type(v)!=int or v<0 for v in numbers):raise ValueError('Incomplete hourly statistics')
   return dict(kind=kind,estimate=sum(numbers)*weight/days,rows=rows,sampledDays=days)
  reply_lo=recent_reply_start(END);reply_meta={}
  monthly=monthly_original_searches(START,END)
  searches=[('replies',reply_lo,END),*monthly]
  def search_task(t):
   kind,lo,hi=t
   if time.monotonic()>=job['started']+DEADLINE_SECONDS-20:raise TimeoutError('Collection deadline reached before search')
   if kind=='replies':
    rows,meta=read_stratified_replies(handle,hi,job['started']+DEADLINE_SECONDS)
    return t,rows,meta
   return t,*read_original_page(handle,lo,hi)
  # Twelve monthly Top pages only; no Latest page or paid automatic retries.
  # Reply/photo quotas stay unchanged and all original-page reservations are made first.
  with concurrent.futures.ThreadPoolExecutor(max_workers=4) as xp,concurrent.futures.ThreadPoolExecutor(max_workers=3) as sp:
   futures={xp.submit(count_task,t):('count',t) for t in tasks};count_calls=len(tasks)
   # Fetch the owner photo before queued monthly searches so slide one is not delayed.
   futures[sp.submit(picture,u.get('profile_image_url_https'))]=('avatar',None)
   for t in searches:
    reservation=140 if t[0]=='replies' else SOCIAL_PAGE_RESERVE
    if units+reservation>MAX_SOCIAL_ITEMS:break
    # Reserve planned pages before launching parallel requests.
    units+=reservation
    futures[sp.submit(search_task,t)]=('search',t)
   for future in concurrent.futures.as_completed(futures):
    category,t=futures[future];settled=False
    try:
     result=future.result()
     if category=='avatar':partial['profile']['avatar']=result or partial['profile'].get('avatar')
     elif category=='count':counts.append(result)
     else:
      t,rows,meta=result;units-=140 if t[0]=='replies' else SOCIAL_PAGE_RESERVE;units+=(meta.get('billableItems',len(rows)) if meta else max(1,len(rows)));kind,lo,hi=t
      settled=True
      if kind=='replies' and meta:
       reply_meta=meta
       if meta.get('error'):errors.append(dict(source='search',kind=kind,message=meta['error']))
      completed.add((kind,lo.isoformat()));received[kind]=received.get(kind,0)+(meta.get('billableItems',len(rows)) if meta else len(rows))
      for raw in rows:
       r=normalize_post(raw,handle,kind,lo,hi)
       if r is None:continue
       if kind=='replies':
        if len(replyrows)<120:replyrows[r['id']]=r
       else:
        prior=posts.get(r['id'])
        if not prior or kind=='posts':posts[r['id']]=r
       for mention in r['mentions']:
        if mention['id'].isdigit():raw_profile_ids[mention['handle'].lower()]=mention['id']
       if r['target'] and r['targetId'].isdigit():raw_profile_ids[r['target'].lower()]=r['targetId']
    except Exception as e:
     code=getattr(e,'code',None)
     errors.append(dict(source=category,kind=t[0] if t else '',message='HTTP '+str(code) if code else str(e)[:100]))
     if category=='search' and not settled:units-=140 if t[0]=='replies' else SOCIAL_PAGE_RESERVE
    for kind,n in COUNT_SAMPLES.items():
     found=[x for x in counts if x['kind']==kind]
     if len(found)==n:partial['metrics'][kind]=round(sum(x['estimate'] for x in found))
    if len(counts)==sum(COUNT_SAMPLES.values()):
     partial['hours']=[0]*24
     for item in counts:
      for row in item['rows']:
       timestamp=parse_date(row['start']);partial['hours'][(timestamp.hour+2)%24]+=row.get('tweet_count',row.get('post_count',0))
     partial['ready'][2]=partial['ready'][3]=True
    if posts:
     partial['top']=sorted(posts.values(),key=lambda p:p['views'] if p['views'] is not None else -1,reverse=True)[:5]
     mentions=collections.Counter(h.lower() for p in posts.values() for h in set(re.findall(r'@([a-zA-Z0-9_]+)',p['text'])) if h.lower()!=handle.lower())
     partial['mentions']=mentions.most_common(5)
     enrich(partial,list(posts.values()))
     for i in [4,5,6,7,9,10]:partial['ready'][i]=True
    # Build people from all readable replies, even where a view counter is absent.
    partial['people']=interaction_people(posts,replyrows,handle)
    partial['peopleCoverage']=dict(scope='observed-outgoing-replies-only',uniqueRecipients=len({p['target'].lower() for p in replyrows.values() if p.get('target') and p['target'].lower()!=handle.lower()}),rankedCandidates=len(partial['people']),originals=len(posts),replies=len(replyrows),ranked=True,limit=120,fromDate=reply_lo.date().isoformat(),toDate=(END-dt.timedelta(days=1)).date().isoformat(),collection=reply_meta,oldestReplyDate=min((p['date'] for p in replyrows.values()),default=None),newestReplyDate=max((p['date'] for p in replyrows.values()),default=None))
    normal=[p for p in posts.values() if p['source']=='top' and p['views'] is not None]
    replysample=[p for p in replyrows.values() if p['views'] is not None]
    pc,rc=partial['metrics']['posts'],partial['metrics']['replies']
    if pc is not None and rc is not None and normal and replysample:
     partial['metrics']['views']=round(pc*sum(p['views'] for p in normal)/len(normal)+rc*sum(p['views'] for p in replysample)/len(replysample));partial['ready'][1]=True
    partial['metrics']['sampleLikes']=sum(p['likes'] for p in posts.values() if p['likes'] is not None) if any(p['likes'] is not None for p in posts.values()) else None
    partial['metrics']['sampleViews']=sum(p['views'] for p in posts.values() if p['views'] is not None) if any(p['views'] is not None for p in posts.values()) else None
    if any(k=='replies' for k,_ in completed):partial['ready'][8]=True
    partial['diagnostics']=dict(costEstimate=round(count_calls*X_COUNT_PRICE+units*SOCIAL_ITEM_PRICE,5),seconds=round(time.monotonic()-job['started'],2),errors=errors.copy(),received=received.copy(),sampleOriginals=len(posts),sampleReplies=len(replyrows),officialCountCalls=count_calls,socialBilledItems=units)
    job['progress']='Building your report from live public data…';publish(job,partial,category)
  # When the search answers carried no view counters (see above), the single-post lookups start now and run beside the remaining steps.
  view_pool=view_future=None;view_sample=set()
  if posts and not any(p.get('views') is not None for p in posts.values()):
   wanted,view_sample=plan_view_fetches(list(posts.values()),list(replyrows.values()))
   view_pool=concurrent.futures.ThreadPoolExecutor(max_workers=1)
   view_future=view_pool.submit(fetch_views,handle,wanted,job['started']+DEADLINE_SECONDS+25)
   job['progress']='Completing view counts…'
  # 240 original results + 140 reply results + 40 incoming + owner + 36 profiles plan $0.1514.
  # Reserve both incoming pages before profile requests; retain unknown reciprocity.
  all_candidates=interaction_people(posts,replyrows,handle,limit=None)
  incoming,incoming_meta=read_incoming_replies(handle,profile.get('profileId',''),END,job['started']+DEADLINE_SECONDS,all_candidates) if units+40<=MAX_SOCIAL_ITEMS else ([],dict(billableItems=0,errors=['Budget limit'],coverage='not-read'))
  units+=incoming_meta['billableItems']
  partial['people']=apply_reciprocity(all_candidates,incoming,list(replyrows.values()),recent_reply_start(END,1))[:36]
  partial['incomingReplyEvidence']=incoming
  partial['peopleRanking']=dict(version='reciprocity-v1',method='confirmed-reciprocity-first',incoming=incoming_meta,confirmedPeople=sum(p.get('reciprocityStatus')=='confirmed' for p in all_candidates),candidateCount=len(all_candidates))
  if incoming_meta.get('errors'):errors.append(dict(source='incoming',message='; '.join(incoming_meta['errors'])))
  prior_people=portrait_cache()
  prior_people.update({p['handle']:p for p in previous_report.get('people',[]) if p.get('avatar')})
  prior_photos={h:p['avatar'] for h,p in prior_people.items()}
  for person in partial['people']:
   person['profileId']=raw_profile_ids.get(person['handle'],'')
   if prior_photos.get(person['handle']):person.update(avatar=prior_photos[person['handle']],photoStatus='cached',displayName=prior_people[person['handle']].get('displayName'),nameObservedAt=prior_people[person['handle']].get('nameObservedAt'))
  billed,missing=resolve_people(partial['people'],raw_profile_ids,max(0,MAX_SOCIAL_ITEMS-units),job['started']+DEADLINE_SECONDS)
  units+=billed
  if missing:errors.append(dict(source='people',message='Some public profiles are unavailable.',handles=missing))
  if view_future is not None:
   try:
    fetched,view_billed,view_failed=view_future.result(timeout=max(1,job['started']+DEADLINE_SECONDS+30-time.monotonic()))
    units+=view_billed
    for (kind,tid),value in fetched.items():
     target=posts.get(tid) if kind=='post' else replyrows.get(tid)
     if target is not None:target['views']=value
    partial['metrics']['views']=model_views(partial['metrics'],list(posts.values()),list(replyrows.values()),view_sample)
    if partial['metrics']['views'] is not None:partial['ready'][1]=True
    partial['viewLookups']=dict(billedItems=view_billed,failedItems=view_failed,posts=sum(1 for k in fetched if k[0]=='post'),replies=sum(1 for k in fetched if k[0]=='reply'))
   except Exception as e:errors.append(dict(source='views',message=str(e)[:100]))
   finally:view_pool.shutdown(wait=False,cancel_futures=True)
  # Keep previously observed leaders: search Top is not guaranteed to return maximum views.
  retain_known_posts(posts,previous_report,handle)
  enrich(partial,list(posts.values()))
  partial['metrics']['sampleLikes']=sum(p['likes'] for p in posts.values() if p.get('likes') is not None) if any(p.get('likes') is not None for p in posts.values()) else None
  partial['metrics']['sampleViews']=sum(p['views'] for p in posts.values() if p.get('views') is not None) if any(p.get('views') is not None for p in posts.values()) else None
  partial['top']=sorted(posts.values(),key=lambda p:p['views'] if p.get('views') is not None else -1,reverse=True)[:5]
  partial['replyEvidence']=[{k:p.get(k) for k in ['id','date','target','targetId']} for p in replyrows.values()]
  partial['creativeCorpus']=list(posts.values())
  partial['creativeFeatures']=creative_analysis.analyze(partial['creativeCorpus'])
  partial['highlightShowcase']=creative_analysis.showcase(partial['creativeCorpus'],partial['creativeFeatures'])
  partial['rankingCandidates']=[{k:p.get(k) for k in ['id','date','views','likes','replyCount','repostCount','quoteCount','bookmarkCount']} for p in posts.values()]
  partial['diagnostics']=dict(costEstimate=round(count_calls*X_COUNT_PRICE+units*SOCIAL_ITEM_PRICE,5),seconds=round(time.monotonic()-job['started'],2),errors=errors,received=received,sampleOriginals=len(posts),sampleReplies=len(replyrows),officialCountCalls=count_calls,socialBilledItems=units,peoplePhotos=sum(bool(p['avatar']) for p in partial['people']))
  # Mark collection finished, with unknown fields visibly unknown instead of a stuck player.
  partial['originalCoverage']=dict(version='monthly-top-v1',monthlyPageLimit=20,latestPageLimit=0,uniquePosts=len(posts),windows=[dict(fromDate=lo.date().isoformat(),endExclusive=hi.date().isoformat(),complete=('top',lo.isoformat()) in completed) for _,lo,hi in monthly])
  partial['ranking']=dict(order='views-desc',scope='collected-posts')
  partial['impressionModel']=dict(originalSample='monthly-top-search',replyViewsSamplePeriod=partial['peopleCoverage'],note='Annual impressions are modeled from monthly Top original candidates and recent replies. Top search is popularity-selected, not a representative sample; this is not measured annual impressions.')
  partial['availability']=dict(counts=len(counts)==sum(COUNT_SAMPLES.values()),writing=bool(posts),impressions=partial['metrics']['views'] is not None,people=bool(partial['people']))
  partial['ready']=[True]*12
  partial['complete']=len(counts)==sum(COUNT_SAMPLES.values()) and len(completed)==len(searches) and bool(posts) and partial['metrics']['views'] is not None and not any(e['source'] in ['count','search'] for e in errors)
  job['report']=partial;job['done']=True
  job['events'].append(dict(stage='complete' if partial['complete'] else 'partial',seconds=round(time.monotonic()-job['started'],3),ready=[True]*12))
  if partial['complete']:cache_save(handle,partial)
  else:job['warning']='Some source data is unavailable. Missing metrics remain unavailable; this result is not cached.'
 except Exception as e:
  job['error']='API access failed (HTTP '+str(e.code)+').' if hasattr(e,'code') else str(e)[:200]

