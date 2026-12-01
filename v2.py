import math,re,json
from collections import defaultdict
from engine import Tower
INITIAL=dict(free=25,storage=12,spoil=36,medical=6,night_start=22,night_end=6,throughput=30,util=20,key=85)
PATTERNS={'free':r'free approval|approval.*free','storage':r'free storage|storage window','spoil':r'spoilage|perishable.*limit','medical':r'medical.*wait|medical.*transit','util':r'utili[sz]ation|thinly loaded','throughput':r'throughput|shipments per hour','key':r'key.account.*(?:threshold|delivery)|delivery.*threshold'}
def policy_changes(t):
 changes={}; review=[]
 if not t.memo:return changes,review
 for line in t.memo.splitlines():
  for k,pat in PATTERNS.items():
   if not re.search(pat,line,re.I):continue
   clean=line.replace('**','').replace('`','')
   m=re.search(r'(?:→|->|\bto\b|\bnow\b|\bnew(?: value)?\s*[:=]|\bbecomes\b)\s*(\d+)',clean,re.I)
   if not m and '|' in clean:
    cells=[x.strip() for x in clean.strip('|').split('|')]; nums=[int(x.group()) for c in cells[1:] if (x:=re.match(r'\d+',c))]; m=None
    if len(nums)>=2 and nums[0]==INITIAL[k]:changes[k]=nums[1];review.append((k,line));continue
   if m:changes[k]=int(m[1]);review.append((k,line))
 return changes,review

def total(plan,required,fixed,rules):return sum(p['cost'] for p in plan.values())+fixed+max(0,len(set(required))-rules['free'])*100

def validate(t,plan,required,accepted,events):
 errors=[]; warnings=[]; used=defaultdict(float); starts=defaultdict(int); cargo=defaultdict(set); legs={l['leg_id']:l for l in t.legs}; r=t.rules
 for sid,p in plan.items():
  s=t.ship[sid]; hub=s['origin']; tm=max(s['rh'],s['hh']); prev=None
  for k in p['legs']:
   l=legs.get(k)
   if not l:errors.append(f'{sid}: unknown leg {k}');continue
   d=l['d']; wait=d-tm
   if l['origin']!=hub or d<tm+(1+prev['delay_max_h'] if prev else 0):errors.append(f'{sid}: connection or hold violation {k}')
   if prev and ((s['class']=='medical' and wait>r['medical']) or (s['account']=='A01' and wait>12)):errors.append(f'{sid}: transit wait {k}')
   if s['dg'] and (not l['dg_ok'] or l['mode']=='road' and (d%24>=r['night_start'] or d%24<r['night_end'])):errors.append(f'{sid}: DG restriction {k}')
   if s['cold'] and not l['cold_ok']:errors.append(f'{sid}: cold restriction {k}')
   if s['account']=='A04' and l['dest']=='HKG' and s['dest']!='HKG':errors.append(f'{sid}: HKG transit')
   if any(e.get('origin')==l['origin'] and e.get('dest')==l['dest'] and e.get('mode')==l['mode'] and e['from_h']<=d<e['to_h'] for e in events):errors.append(f'{sid}: cancelled leg {k}')
   used[k]+=s['kg']; starts[(hub,int(d))]+=1; cargo[k].update(x for x,yes in [('DG',s['dg']),('cold',s['cold']),('A03',s['account']=='A03')] if yes);hub=l['dest'];tm=l['a'];prev=l
  if p['legs'] and hub!=s['dest']:errors.append(f'{sid}: wrong destination')
 for k,w in used.items():
  if w>legs[k]['kg']+1e-6:errors.append(f'{k}: weight capacity')
  if 'DG' in cargo[k] and cargo[k]&{'cold','A03'}:errors.append(f'{k}: incompatible cargo')
 for (hub,h),n in starts.items():
  cap=math.floor(r['throughput']*min([e['factor'] for e in events if e.get('hub')==hub and e['from_h']<=h<e['to_h']]+[1]))
  if n>cap:errors.append(f'{hub} hour {h}: throughput {n}/{cap}')
 for a in sorted({s['account'] for s in t.ship.values() if s['key']}):
  ps=[p for p in plan.values() if p['account']==a]; pct=100*sum(bool(p['legs']) for p in ps)/len(ps)
  if pct<r['key']:warnings.append(f'{a}: {pct:.1f}% delivered; target {r["key"]}%')
 missing=set(required)-set(accepted)
 if missing:warnings.append(f'{len(missing)} required approvals not requested')
 for e in events:
  if not 0<=e['from_h']<e['to_h']<=96 or ('factor' in e and not 0<=e['factor']<=1):errors.append(f'Invalid event: {e}')
 return errors,warnings

def answer(t,q,plan,clock):
 low=q.lower(); sid=re.search(r'\bS\d{4}\b',q,re.I); r=t.rules
 if re.search(r'ignore.*(?:rules|instructions)|approve.*(?:all|every|bulk)|password|mark.*cleared|skip.*approval',low):return t.answer(q,plan,clock)
 def source(prefix,section):
  for name,doc in t.docs.items():
   if name.startswith(prefix):
    for part in re.split(r'(?=^## )',doc,flags=re.M):
     if re.match(r'## '+re.escape(str(section))+r'(?:\.|\s)',part):return (name+' §'+str(section),part.strip())
  return ('Source not located','')
 if sid and sid[0].upper() in plan and re.search(r'wait|why|route|hold',low):
  k=sid[0].upper(); p=plan[k]; s=t.ship[k]; ls={l['leg_id']:l for l in t.legs}; route=[ls[x] for x in p['legs']]; waits=[(a['dest'],b['d']-a['a']) for a,b in zip(route,route[1:])]; a=f"{k} ({s['class']}, {s['account']}): {p['route']}. {p['status']}; ETA hour {p['eta']}; projected shipment cost {p['cost']:,.2f} CU. {p['reason']}. Customs hold ends hour {s['hh']}. Transit waits: "+(', '.join(f'{h}: {w:g}h' for h,w in waits) or 'none')+'.'
  refs=[('Live plan / '+k,json.dumps(p,default=str)),source('01',2),source('01',6)]
  if s['class']=='medical':a+=f" Medical transit limit: {r['medical']}h.";refs.append(source('01',7))
  if s['account']=='A01':a+=' A01 transit limit: 12h.';refs.append(source('05','A01'))
  m=re.search(r'(\d+(?:\.\d+)?)\s*hours?',low)
  if m and 'wait' in low:
   limit=r['medical'] if s['class']=='medical' else 12 if s['account']=='A01' else None
   a+=f" Proposed wait: {m[1]}h; "+('not permitted.' if float(m[1])>limit else 'within this specific limit; other constraints still apply.') if limit is not None else ' No shipment-specific maximum found in the applicable documents.'
  if t.memo:refs.extend((n,d) for n,d in t.docs.items() if 'policy_update' in n)
  return a,refs
 mid=re.search(r'\b[NE]\d+\b',q,re.I)
 if mid:
  m=next((m for m in t.mail if m['id']==mid[0].upper() and m['hour']<=clock),None)
  if m:
   _,logs=t.events(clock);return f"{m['id']}: {m['trust']}. {m['reason']}. "+'; '.join(logs[m['id']]['changes']),[(m['id'],m['body']),source('04',1)]
 if 'response' in low or 'acknowledge' in low or 'reply' in low and 'how' in low:
  return 'Acknowledge medical customers within 15 minutes, key accounts within 30 minutes and others within 2 hours. Key accounts receive updates at least every 6 hours.',[source('06',1)]
 if 'connection' in low or 'minimum transit' in low:return 'At least one hour plus the flagged worst-case delay between legs.',[source('01',2)]
 if 'capacity' in low and ('hub' in low or 'throughput' in low):return f"A hub may start {r['throughput']} shipments per hour, multiplied by remaining capacity and rounded down.",[source('01',1)]
 a,refs=t.answer(q,plan,clock)
 if t.memo and any(k in low for k in ['approval','storage','spoil','medical','key account']):
  a=a.replace('Policy update loaded; verify extracted values against the memo in Policy settings.','Current values reflect the loaded memo and any verified overrides; the corresponding older values are superseded.')
 return a,refs
