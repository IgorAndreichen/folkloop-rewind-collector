"""Local, evidence-linked editorial features. No requests, no annual extrapolation."""
import collections,re,statistics
import report_analysis
VERSION='creative-v1'
EDGE=set('a an the and or but to of in on at for with from is are was were i my your our it this that you'.split())

def analyze(posts):
 rows=list({p['id']:p for p in posts if p.get('id') and p.get('text')}.values())
 phrases=collections.defaultdict(set);phrase_display={}
 for p in rows:
  for sentence in re.split(r'[.!?？\n,;:]+',report_analysis.clean_text(p['text'])):
   words=re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?",sentence,re.UNICODE)
   for length in [2,3,4]:
    for i in range(len(words)-length+1):
     part=words[i:i+length];tokens=[w.lower() for w in part]
     if tokens[0] in EDGE or tokens[-1] in EDGE or all(w in report_analysis.STOP for w in tokens):continue
     phrase=' '.join(tokens);phrases[phrase].add(p['id']);phrase_display.setdefault(phrase,' '.join(part))
 choices=[(phrase,ids) for phrase,ids in phrases.items() if len(ids)>=3]
 choices.sort(key=lambda item:(-len(item[1])*(1+.1*(len(item[0].split())-2)),-len(item[0].split()),item[0]))
 signature=dict(text=phrase_display[choices[0][0]],postIds=sorted(choices[0][1]),postCount=len(choices[0][1])) if choices else None
 groups={'Conversation Starter':[], 'Daily Cheerleader':[], 'Story Sharer':[]}
 for p in rows:
  text=p['text']
  if '?' in text or '？' in text:groups['Conversation Starter'].append(p['id'])
  if re.search(r'\b(?:wish(?:ing)?|hope you|enjoy|happy|have a (?:great|good|lovely)|good (?:morning|evening|night))\b',text,re.I):groups['Daily Cheerleader'].append(p['id'])
  if re.search(r"\b(?:i (?:built|learned|tried|made)|my experience|we built|working on|ive been|i've been)\b",text,re.I):groups['Story Sharer'].append(p['id'])
 winners=sorted(groups,key=lambda title:-len(groups[title]));title=winners[0] if winners and len(groups[winners[0]])>=max(3,len(rows)*.3) else None
 descriptions={'Conversation Starter':'You ask the questions that keep people talking.','Daily Cheerleader':'Warm welcomes. Good wishes. A little lift for the timeline.','Story Sharer':'You turn what you build and learn into stories worth sharing.'}
 style=dict(title=title,description=descriptions[title],postIds=groups[title],signals=[{'label':name,'count':len(ids)} for name,ids in groups.items() if len(ids)>=3]) if title else None
 topic_stats=[]
 for label,pattern in report_analysis.TOPICS:
  matched=[p for p in rows if pattern.search(report_analysis.clean_text(p['text']))]
  replies=[p for p in matched if isinstance(p.get('views'),int) and p['views']>=100 and isinstance(p.get('replyCount'),int)]
  saves=[p for p in matched if isinstance(p.get('views'),int) and p['views']>=100 and isinstance(p.get('bookmarkCount'),int)]
  if len(matched)<3:continue
  topic_stats.append(dict(label=label,postIds=[p['id'] for p in matched],postCount=len(matched),replyRate=statistics.median(p['replyCount']/p['views'] for p in replies) if len(replies)>=3 else None,saveRate=statistics.median(p['bookmarkCount']/p['views'] for p in saves) if len(saves)>=3 and sum(p['bookmarkCount'] for p in saves)>=3 else None,badge=None))
 # AI and coding can describe the same posts; merge identical evidence instead of inventing a tie-break.
 ai=next((t for t in topic_stats if t['label']=='AI'),None);coding=next((t for t in topic_stats if t['label']=='Coding'),None)
 if ai and coding and set(ai['postIds'])==set(coding['postIds']):
  combined=dict(ai,label='AI & coding');topic_stats=[t for t in topic_stats if t['label'] not in ['AI','Coding']]+[combined]
 for key,badge in [('replyRate','Gets people talking'),('saveRate','Worth saving')]:
  eligible=sorted([t for t in topic_stats if t[key] is not None],key=lambda t:-t[key])
  if len(eligible)>=2 and eligible[0][key]>0 and eligible[0][key]>=1.2*max(eligible[1][key],1e-9) and eligible[0].get('badge') is None:eligible[0]['badge']=badge
 rate_awards=[]
 for key,minimum,title in [('replyCount',5,'Conversation spark'),('bookmarkCount',2,'Worth saving')]:
  eligible=[p for p in rows if isinstance(p.get('views'),int) and p['views']>=500 and isinstance(p.get(key),int) and p[key]>=minimum]
  eligible.sort(key=lambda p:(-p[key]/p['views'],p['id']))
  if not eligible:continue
  best=eligible[0]
  if len(eligible)>1 and best[key]/best['views']<=eligible[1][key]/eligible[1]['views']:continue
  rate_awards.append(dict(title=title,postId=best['id'],metric=key,count=best[key],views=best['views'],rate=best[key]/best['views']))
 return dict(version=VERSION,postIds=[p['id'] for p in rows],signature=signature,style=style,topics=topic_stats,rateAwards=rate_awards)

def showcase(posts,features):
 by_id={p['id']:p for p in posts};chosen=[]
 def add(post_id):
  if post_id in by_id and post_id not in chosen:chosen.append(post_id)
 for key in ['views','replyCount']:
  known=[p for p in posts if isinstance(p.get(key),int)]
  if known:add(max(known,key=lambda p:p[key])['id'])
 for award in features.get('rateAwards',[]):add(award['postId'])
 known=[p for p in posts if isinstance(p.get('repostCount'),int) and p['repostCount']>0]
 if known:add(max(known,key=lambda p:p['repostCount'])['id'])
 for p in sorted(posts,key=lambda p:p.get('views') if isinstance(p.get('views'),int) else -1,reverse=True):add(p['id'])
 return [by_id[uid] for uid in chosen[:5]]
