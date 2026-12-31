"""Deterministic local analysis of already collected public writing. No network/LLM."""
import collections, datetime as dt, math, re, unicodedata
VERSION = 'writing-v2'
STOP = set('a an the this these those with that what your yours you just from more about like some already when where still into than actually back even will after they another have has had around need there here everything keep through before every much most same right them been https http www com and for are was were its it not but all our out can could would should how who why which also only very really their then too now get got let one two any each other over under again because make made way going want know think well'.split())
# Count posts containing a theme, not repeated keywords within a single post.
TOPICS = [
 ('Web3', r'\b(?:web3|crypto|blockchain|onchain|defi|nfts?|tokens?|wallets?|ethereum|solana|bitcoin|airdrop|wallchain)\b'),
 ('AI', r'\b(?:ai|artificial intelligence|llms?|chatgpt|gpt|claude|grok|gemini|machine learning)\b'),
 ('Coding', r'\b(?:coding|code|javascript|typescript|python|programming|github|debug|developer|developers|apis?|sdk)\b'),
 ('Building products', r'\b(?:building|built|launching|launched|product|products|startup|startups|extension|folkloop|prototype|shipping|shipped)\b'),
 ('Community', r'\b(?:community|communities|friends|friendship|family|homies|together|supporting|support each other)\b'),
 ('Markets', r'\b(?:trading|trader|traders|market|markets|investing|investment|price|prices|bullish|bearish|portfolio)\b'),
 ('Gaming', r'\b(?:gaming|gamer|gamers|gameplay|videogames|esports|playstation|xbox)\b'),
 ('Sport', r'\b(?:football|basketball|tennis|soccer|league|championship|tournament)\b'),
 ('Daily life', r'\b(?:weekend|sunday|saturday|coffee|breakfast|summer|winter|snow|snowstorm|weather|morning|evening)\b'),
 ('Art and design', r'\b(?:artwork|artist|artists|illustration|design|designer|photography)\b'),
]
TOPICS = [(label,re.compile(pattern,re.I)) for label,pattern in TOPICS]

def clean_text(text):
 return re.sub(r'https?://\S+|@\w+', ' ', str(text or ''))

def emoji_tokens(text):
 """Preserve variation selectors, skin tones, flags and ZWJ sequences."""
 def base(ch):
  n=ord(ch)
  return 0x1F300<=n<=0x1FAFF or 0x2600<=n<=0x27BF or 0x1F1E6<=n<=0x1F1FF
 result=[];i=0
 while i<len(text):
  if not base(text[i]):i+=1;continue
  token=text[i];flag=0x1F1E6<=ord(text[i])<=0x1F1FF;i+=1
  if flag and i<len(text) and 0x1F1E6<=ord(text[i])<=0x1F1FF:token+=text[i];i+=1
  while i<len(text):
   n=ord(text[i])
   if n in [0xFE0F,0xFE0E] or 0x1F3FB<=n<=0x1F3FF:token+=text[i];i+=1
   elif text[i]=='\u200d' and i+1<len(text) and base(text[i+1]):token+=text[i:i+2];i+=2
   else:break
  result.append(token)
 return result

PORTRAIT_TITLES = {
 'Web3':'Web3 Explorer', 'AI':'AI Explorer', 'Coding':'Code Builder',
 'Building products':'Product Builder', 'Community':'Community Connector',
 'Markets':'Market Watcher', 'Gaming':'Game Enthusiast', 'Sport':'Sports Fan',
 'Daily life':'Everyday Storyteller', 'Art and design':'Creative Mind',
}

def conversation_style(metrics):
 posts,replies=metrics.get('posts'),metrics.get('replies')
 valid=lambda n:isinstance(n,(int,float)) and not isinstance(n,bool) and math.isfinite(n) and n>=0
 if valid(posts) and valid(replies) and replies>posts and replies>0:
  title='Conversation Keeper';description='You wrote more replies than original posts, keeping the conversation going.';evidence=['Replies outnumber original posts']
 elif valid(posts) and valid(replies) and posts>replies and posts>0:
  title='Original Voice';description='You published more original posts than replies, sharing your own ideas.';evidence=['Original posts outnumber replies']
 else:return None
 return dict(title=title,description=description,evidence=evidence)

def portrait(metrics,topics,words):
 for topic in topics:
  label=topic.get('label') if isinstance(topic,dict) else topic
  if label in PORTRAIT_TITLES:
   return dict(title=PORTRAIT_TITLES[label],description='You keep coming back to '+label+'.',evidence=['Topics: '+', '.join(t.get('label','') if isinstance(t,dict) else t for t in topics[:3])])
 return None

def analyze(report,posts):
 rows=[];seen=set()
 for p in posts:
  if not isinstance(p,dict) or not p.get('text'):continue
  key=str(p.get('id') or p['text'])
  if key in seen:continue
  seen.add(key);rows.append(p)
 wc=collections.Counter();ec=collections.Counter();matches={label:[] for label,_ in TOPICS};months=set()
 for p in rows:
  text=clean_text(p['text']);tokens=re.findall(r"[^\W\d_]{3,}(?:'[^\W\d_]+)?",text.lower())
  wc.update(w for w in tokens if w not in STOP and not w.startswith(('http','www')))
  ec.update(emoji_tokens(text))
  for label,pattern in TOPICS:
   if pattern.search(text):matches[label].append(str(p.get('id') or len(rows)))
  try:months.add(dt.date.fromisoformat(str(p.get('date',''))[:10]).strftime('%Y-%m'))
  except ValueError:pass
 # At least two independently observed posts; no invented topics to fill slots.
 topics=[dict(label=label,postCount=len(ids),evidencePostIds=ids[:8]) for label,ids in matches.items() if len(ids)>=2]
 topics.sort(key=lambda t:-t['postCount']);topics=topics[:4]
 words=[w for w,n in wc.most_common(6)]
 report.update(interests=topics,words=words,emoji=[e for e,n in ec.most_common(4)],
   writing=dict(version=VERSION,samplePostCount=len(rows),monthsCovered=len(months),
     topicMethod='Local keyword matches per distinct post; at least two posts per theme.',
     wordCounts=[list(x) for x in wc.most_common(6)],emojiCounts=[list(x) for x in ec.most_common(4)]))
 report['identity']=portrait(report.get('metrics',{}),topics,words)
 report['conversationStyle']=conversation_style(report.get('metrics',{}))
 return report
