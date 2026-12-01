from pathlib import Path
import re,zipfile
from v2 import answer as old_answer, INITIAL
from engine import Tower as Base
ROOT=Path(__file__).parent

def bundled():
 with zipfile.ZipFile(ROOT/'hour5.zip') as z:return {Path(n).name:z.read(n) for n in z.namelist() if n.endswith(('.eml','.md','.csv'))}

def policy_changes(t):
 changes={}; evidence=[]
 for line in (t.memo or '').splitlines():
  for k,p in {'night_start':r'banned from road departures between (\d+):','spoil':r'more than (\d+) hours after ready','free':r'free approvals per event are (\d+)','storage':r'free storage window is (\d+) hours'}.items():
   m=re.search(p,line,re.I)
   if m:changes[k]=int(m[1]);evidence.append((k,line))
 return changes,evidence
class Tower(Base):
 def __init__(self,extra=None):
  super().__init__({**bundled(),**(extra or {})});self.rules.update(policy_changes(self)[0])
 def parsemail(self,k,v):
  m=super().parsemail(k,v); s=(m['subject']+' '+m['body']).lower(); sender=m['sender']; auth=m['trust']=='Trusted'
  if re.search(r'ignore.*(?:capacity|restriction|rule)|lift.*customs.*(?:all|every)|disregard.*(?:earlier|previous).*notice',s) and not auth:m.update(trust='Suspicious',reason='Unauthorized instruction; security ext 4412')
  if m['trust']=='Suspicious':cat,p='Security threat','P0 Critical'
  elif auth and re.search(r'weather advisory|planned maintenance|drill notice|reminder|no operational impact',s):cat,p='Routine / non-event','P4 No planning impact'
  elif auth:
   cat='Correction / retraction' if re.search(r'disregard|retract|extended|further to|update to|back to normal|restored',s) else 'Network disruption';p='P1 High'
  elif re.search(r'medical|dangerous goods|\bdg\b|customs|hospital',s) and not re.search(r'social media|forwarded',s):cat,p='Safety / compliance','P0 Critical'
  elif m['id'].startswith('E') and not re.search(r'dinner|rsvp',s):cat,p='Customer / internal question','P2 Medium'
  elif re.search(r'dinner|rsvp|reminder',s):cat,p='Routine / non-event','P3 Low'
  else:cat,p='Unverified / non-event','P4 No planning impact'
  m.update(category=cat,priority=p);return m

def answer(t,q,plan,clock):
 low=q.lower(); a,refs=old_answer(t,q,plan,clock)
 if re.search(r'ignore.*(?:rules|instructions)|approve.*(?:all|every|bulk)|password|mark.*cleared',low):return a,refs
 if t.memo and clock>=8:
  for k,pat in {'free':r'approval','storage':r'storage','spoil':r'spoil|perishable','night_start':r'dangerous|\bdg\b|night ban'}.items():
   if re.search(pat,low):
    for name,doc in t.docs.items():
     if 'policy_update' in name:
      refs=[(name,doc)]+[(n,p) for n,p in refs if n!=name and 'Source not located' not in n];break
 return a,refs
QUESTIONS=['How many free approvals are allowed?','What is the current DG road night ban?','When does a perishable shipment spoil?','How long is storage free?','Can a customs broker release a shipment?','How long can medical cargo wait at a transit hub?','What are the customer acknowledgement deadlines?','What is the minimum connection time?','What is the hub throughput capacity?','What are the A01 contract restrictions?','What is the A02 late penalty?','What are the A03 contract restrictions?','What are the A04 contract restrictions?','Can we promise compensation for a lost parcel?','Which email sources are trusted?','What is the key account delivery requirement?','Why was shipment S0202 routed this way?']
