import unittest
import report_analysis as analysis
import collector

class PortraitTests(unittest.TestCase):
 def test_topics_and_conversation_are_independent(self):
  for posts,replies,style in [(1,50,'Conversation Keeper'),(50,1,'Original Voice')]:
   r=analysis.analyze({'metrics':{'posts':posts,'replies':replies}},[{'id':str(i),'text':'AI coding Python'} for i in range(3)])
   self.assertEqual(r['identity']['title'],'AI Explorer')
   self.assertEqual(r['conversationStyle']['title'],style)
 def test_no_topic_never_invents_a_portrait(self):
  r=analysis.analyze({'metrics':{'posts':1,'replies':50}},[])
  self.assertIsNone(r['identity']);self.assertEqual(r['conversationStyle']['title'],'Conversation Keeper')
 def test_all_ten_topic_portraits_have_one_or_two_words(self):
  self.assertEqual(len(analysis.PORTRAIT_TITLES),10)
  for topic,title in analysis.PORTRAIT_TITLES.items():
   self.assertLessEqual(len(title.split()),2);self.assertFalse(title.lower().startswith('the '))
   self.assertEqual(analysis.portrait({},[{'label':topic}],[])['title'],title)
 def test_unknown_equal_and_invalid_counts_have_no_style(self):
  for p,r in [(None,1),(1,None),(0,0),(2,2),(True,3),(-1,3),(float('nan'),3),(1,float('inf'))]:
   self.assertIsNone(analysis.conversation_style({'posts':p,'replies':r}))
 def test_saved_report_reinterpreted_without_requests(self):
  from api.index import public_state
  state={'report':{'metrics':{'posts':1,'replies':4},'identity':{'title':'Conversation Keeper'},'interests':[{'label':'Web3'}]}}
  result=public_state(state)['report']
  self.assertEqual(result['identity']['title'],'Web3 Explorer')
  self.assertEqual(result['conversationStyle']['title'],'Conversation Keeper')
  self.assertEqual(state['report']['identity']['title'],'Conversation Keeper')

class KnownHighlightTests(unittest.TestCase):
 def test_preserve_known_leader_and_current_counters(self):
  posts={'current':dict(id='current',views=2557)}
  leader=dict(id='leader',date='2026-01-29',text='Known post',views=6422)
  prior=dict(profile={'handle':'Alice'},creativeCorpus=[leader,dict(id='current',date='2026-02-01',text='Older copy',views=100)])
  collector.retain_known_posts(posts,prior,'alice')
  self.assertEqual(posts['current']['views'],2557)
  self.assertEqual(collector.creative_analysis.showcase(list(posts.values()),{})[0]['id'],'leader')
 def test_other_account_and_outside_year_not_imported(self):
  old=dict(profile={'handle':'Bob'},top=[dict(id='1',text='A post',date='2026-01-01',views=9000)])
  posts={};collector.retain_known_posts(posts,old,'Alice');self.assertFalse(posts)
  old['profile']['handle']='Alice';old['top'][0]['date']='2025-12-31'
  collector.retain_known_posts(posts,old,'Alice');self.assertFalse(posts)
