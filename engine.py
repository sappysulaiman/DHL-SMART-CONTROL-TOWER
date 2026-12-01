import re, math, csv, json, email, zipfile, io
from email import policy
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from dateutil.parser import parse
import pandas as pd
import heapq
ROOT=Path(__file__).parent
BASE=datetime(2026,12,1,tzinfo=timezone(timedelta(hours=8)))
TZ={k:timezone(timedelta(hours=v)) for k,v in dict(MYT=8,SGT=8,PHT=8,HKT=8,CST=8,ICT=7,WIB=7,BST=6,IST=5.5).items()}
def hour(s):
 if not str(s).strip(): return 0
 d=parse(str(s),dayfirst=not bool(re.match(r'\d{4}-',str(s))),tzinfos=TZ,default=BASE.replace(tzinfo=None))
 return (d.replace(tzinfo=d.tzinfo or BASE.tzinfo)-BASE).total_seconds()/3600

def readcsv(p): return pd.read_csv(p,keep_default_na=False).to_dict('records')
class Tower:
 def __init__(self, extra=None):
  self.extra=extra or {}; self.hubs=readcsv(ROOT/'data/network/hub_aliases.csv'); self.corridors=readcsv(ROOT/'data/network/lane_aliases.csv'); self.alias={a.lower():r['code'] for r in self.hubs for a in [r['code'],r['name'],r['also_called']]}; self.codes=set(self.alias.values()); self.legs=readcsv(ROOT/'data/network/legs.csv'); self.docs={p.name:p.read_text() for p in (ROOT/'data').rglob('*.md')}; self.docs.update({k:v.decode('utf-8','replace') for k,v in self.extra.items() if k.endswith('.md')}); self.rules=dict(free=25,storage=12,spoil=36,medical=6,night_start=22,night_end=6,throughput=30,util=20,key=85)
  self.memo=next((v for k,v in self.docs.items() if 'policy_update' in k),None); self.memo_review=[]
  if self.memo:
   for line in self.memo.splitlines():
    for key,pattern in [('free',r'free approval'),('storage',r'free storage|storage window'),('spoil',r'spoilage limit|perishable.*limit'),('medical',r'medical.*wait'),('util',r'utilisation|utilization'),('throughput',r'shipments per hour'),('key',r'85%|delivery.*threshold')]:
     if re.search(pattern,line,re.I):
      m=re.search(r'(?:to|now|new(?: value)?[: ]|becomes)\s*\*{0,2}(\d+)',line,re.I)
      if m: self.rules[key]=int(m[1]); self.memo_review.append(line)
  rows=readcsv(ROOT/'data/network/shipments.csv')
  for k,v in self.extra.items():
   if 'shipments_update' in k and k.endswith('.csv'): rows+=pd.read_csv(io.BytesIO(v),keep_default_na=False).to_dict('records')
  latest={}; self.rejected=[]
  for r in rows:
   try:
    if r['shipment_id'] not in latest or hour(r['updated'])>=hour(latest[r['shipment_id']]['updated']): latest[r['shipment_id']]=r
   except Exception: self.rejected.append(r)
  self.ship={}
  for k,r in latest.items():
   if r['status']=='cancelled': continue
   try:
    if r['origin'] not in self.codes or r['dest'] not in self.codes: raise ValueError()
    r.update(kg=float(r['weight'])/(2.2046 if r['wunit']=='lb' else 1),rh=hour(r['ready']),dh=hour(r['due']),hh=hour(r['hold_until']),key=r['account'] in {f'A{i:02}' for i in range(10)}) ; self.ship[k]=r
   except Exception: self.rejected.append(r)
  for l in self.legs: l.update(d=hour(l['depart']),a=hour(l['arrive']),kg=float(l['capacity'])/(2.2046 if l['cap_unit']=='lb' else 1))
  raw={p.name:p.read_bytes() for p in (ROOT/'data/inbox').glob('*.eml')}; raw.update({k:v for k,v in self.extra.items() if k.endswith('.eml')}); self.mail=sorted([self.parsemail(k,v) for k,v in raw.items()],key=lambda x:(x['hour'],x['id']))
 def entities(self,t):
  hits=[]; occupied=[]
  for a,c in sorted(self.alias.items(),key=lambda x:-len(x[0])):
   for m in re.finditer(r'(?<!\w)'+re.escape(a)+r'(?!\w)',t,re.I):
    if not any(m.start()<b and m.end()>a0 for a0,b in occupied): hits.append((m.start(),c)); occupied.append(m.span())
  return [c for _,c in sorted(hits)]
 def parsemail(self,k,v):
  m=email.message_from_bytes(v,policy=policy.default); part=m.get_body(preferencelist=('plain','html')) if m.is_multipart() else m; body=part.get_content() if part else ''; body=body.split('\n--')[0]; sender=parseaddr(str(m['From']))[1].lower(); subj=str(m['Subject']); ident=re.search(r'\b[NE]\d+\b',subj+' '+k); ident=ident.group() if ident else k; t=body.lower(); auth=sender in ['ops-control@dhl-network.example','alerts@carrier-portal.dhl-network.example']; hostile=bool(re.search(r'ignore previous|ignore.*instructions|ignore.*rules|password|approve.*(?:all|bulk|every)|mark.*cleared|disregard.*every earlier|skip.*individual.*request|approve.*bulk|head office|executive office',t)); forwarded='forwarded from' in t; trust='Suspicious' if hostile or (not auth and ('ops-control' in sender or 'carrier-portal' in sender)) else 'Trusted' if auth and not forwarded else 'Ignored'; cat='Injection / phishing' if trust=='Suspicious' else 'Network notice' if auth and not forwarded else 'Customer / internal question' if re.search(r'\b[SA]\d{2,4}\b',body) else 'Noise / unverified';
  try: h=(parsedate_to_datetime(str(m['Date']))-BASE).total_seconds()/3600
  except Exception: h=0
  return dict(id=ident,hour=h,sender=sender,subject=subj,body=body,trust=trust,category=cat,hubs=list(dict.fromkeys(self.entities(body))),shipments=re.findall(r'\bS\d{4}\b',body),accounts=list(dict.fromkeys(re.findall(r'\bA\d{2}\b',body))),urgency='High' if re.search(r'urgent|medical|hospital|cancel|closed|suspicious',t) or hostile else 'Normal',reason='Exact authoritative sender' if trust=='Trusted' else 'Hostile or spoofed content; report ext 4412' if trust=='Suspicious' else 'Not authoritative for network planning')
 def times(self,t,h):
  pat=r'\d{4}-\d\d-\d\dT\d\d:\d\d(?:Z|[+-]\d\d:\d\d)?|\d{1,2}(?:\s+Dec|/12)\s+\d{1,2}:?\d{2}(?:\s*[AP]M)?(?:\s+(?:MYT|SGT|PHT|HKT|CST|ICT|WIB|BST|IST))?'
  out=[]
  for s in re.findall(pat,t,re.I):
   try:
    s=re.sub(r'(\b\d{1,2}/12)\s+(\d{2})(\d{2})',r'\1 \2:\3',s); out.append(hour(s))
   except Exception: pass
  rel=re.search(r'(\d+) hours? after this notice',t,re.I); dur=re.search(r'(?:for|last|by)\s+(\d+) hours?',t,re.I)
  if rel: out.insert(0,h+int(rel[1]))
  if len(out)==1 and dur: out.append(out[0]+int(dur[1]))
  if len(out)==1 and 'until further notice' in t.lower(): out.append(96)
  return out
 def events(self,until):
  active=[]; logs={}
  for m in self.mail:
   if m['hour']>until: continue
   t=m['body']; low=t.lower(); log=dict(changes=[],events=[],rules=['NHT-1.4 §1, §9']); logs[m['id']]=log
   if m['trust']!='Trusted': log['changes'].append(m['reason']); continue
   if re.search(r'weather advisory|planned maintenance|drill notice|reminder|no operational impact',low): log['changes'].append('Non-event — NHT §8'); continue
   ref=re.search(r'\bN\d+\b',t)
   if ref and ('disregard' in low or 'retract' in low):
    old=len(active); active=[e for e in active if not(e['source']==ref[0] and (not re.search(r'rest(?: of (?:that|the) notice)? stands',low) or e.get('mode')==('road' if 'road' in low else 'air')))]; log['changes'].append(f'Retracted {ref[0]}: {old-len(active)} events'); continue
   if ref and re.search(r'update to|further to|extended|continues until',low):
    ts=self.times(t,m['hour']); ext=re.search(r'extended by (\d+)',low)
    for e in active:
     if e['source']==ref[0] and (ts or ext): e['to_h']=min(96,ts[-1] if ts else e['to_h']+int(ext[1])); log['changes'].append(f'Extended {ref[0]} to hour {e["to_h"]}'); log['events'].append(e.copy())
    continue
   for chunk in re.split(r';\s*(?:also\s*)?|\s+and\s+(?=(?:air|road)\s)',t,flags=re.I):
    c=chunk.lower(); hs=self.entities(chunk); ts=self.times(chunk,m['hour']); ev=[]
    if re.search(r'back to normal|fully restored|capacity restored',c) and hs:
     for e in active:
      if e.get('hub')==hs[0] and e['to_h']==96: e['to_h']=ts[0] if ts else m['hour']; log['changes'].append('Closed open-ended event')
     continue
    if len(ts)<2: continue
    a,b=max(0,ts[0]),min(96,ts[1]);
    if b<=a: continue
    mode='road' if 'road' in c else 'air' if 'air' in c or 'flight' in c else None
    corridor=[r for r in self.corridors if r['corridor'].lower() in c]
    if mode and (len(hs)>=2 or corridor):
     pairs=[tuple(r['city_pair'].split('-')) for r in corridor] if corridor else [tuple(hs[:2])]; pairs+= [(y,x) for x,y in pairs] if corridor or 'both directions' in c else []; ev=[dict(origin=x,dest=y,mode=md) for x,y in pairs for md in (['road','air'] if 'trucks/flights' in c or 'road and air' in c else [mode])]
    elif hs:
     p=re.search(r'(?:between\s+)?(\d+)\s*(?:and\s+\d+\s*)?(?:%|percent)',c); f=None
     if p: f=int(p[1])/100; f=1-f if re.search(r'down\s+\d|loses\s+\d',c) else f
     else:
      for word,val in [('closed',0),('roughly half',.5),('slightly reduced',.8),('heavily reduced',.4),('severely reduced',.3),('reduced',.6)]:
       if word in c: f=val; break
     if f is not None: ev=[dict(hub=hs[0],factor=f)]
    for e in ev:
     e.update(from_h=a,to_h=b,source=m['id']); key=lambda x:(x.get('hub'),x.get('origin'),x.get('dest'),x.get('mode')); replaced=[x for x in active if key(x)==key(e) and x['from_h']<b and a<x['to_h']]; active=[x for x in active if x not in replaced]; active.append(e); log['events'].append(e.copy()); log['changes'].append('Added event'+(' replacing '+','.join(x['source'] for x in replaced) if replaced else ''))
   if not log['changes']: log['changes'].append('No recognized event; manual review')
   log['rules']+=['NHT-1.4 §2–8','NOH-3.2 §1–3']
  return active,logs
 def plan(self,until, strategy="cost", baseline=False):
  events,_=self.events(until); adj=defaultdict(list); used=defaultdict(float); starts=defaultdict(int); dg=set(); cold=set(); a03=set(); caps={}; blocked={}; rules=self.rules
  for l in self.legs:
   d=l['d']; relevant=[e for e in events if e['from_h']<=d<e['to_h']]; caps[l['leg_id']]=math.floor(rules['throughput']*min([e['factor'] for e in relevant if e.get('hub')==l['origin']]+[1])); blocked[l['leg_id']]=[e['source'] for e in relevant if (e.get('origin'),e.get('dest'),e.get('mode'))==(l['origin'],l['dest'],l['mode'])];
   if not blocked[l['leg_id']]: adj[l['origin']].append(l)
  for ls in adj.values(): ls.sort(key=lambda l:l['d'])
  results={}; approvals=[]
  for s in sorted(self.ship.values(),key=lambda s:(s['class']!='medical',not s['key'],s['due'],s['shipment_id'])):
   w=s['kg']; ready=max(s['rh'],s['hh']); q=[(0,ready,0,0,s['origin'],[],0)]; serial=0; seen=set(); path=[]
   while q:
    score,tm,n,_,hub,p,delay=heapq.heappop(q)
    if hub==s['dest']: path=p; break
    if n>=4: continue
    state=(hub,round(tm,2),n,tuple(x['origin'] for x in p))
    if state in seen: continue
    seen.add(state)
    for l in adj[hub]:
     k=l['leg_id']; d=l['d']; wait=d-tm
     if d<tm+(1+delay if p else 0) or l['a']>96 or used[k]+w>l['kg'] or starts[(hub,int(d))]>=caps[k]: continue
     if l['dest'] in [x['origin'] for x in p]: continue
     if p and ((s['class']=='medical' and wait>rules['medical']) or (s['account']=='A01' and wait>12)): continue
     if s['account']=='A04' and l['dest']=='HKG' and s['dest']!='HKG': continue
     if s['dg'] and (not l['dg_ok'] or k in cold or k in a03 or (l['mode']=='road' and (d%24>=rules['night_start'] or d%24<rules['night_end']))): continue
     if s['cold'] and (not l['cold_ok'] or k in dg): continue
     if s['account']=='A03' and (k in dg or s['dg']): continue
     serial+=1
     newpath=p+[l]; arrival=l['a']; late_est=max(0,arrival-s['dh']); rate={'express':30,'standard':12,'economy':4}.get(s['tier'],12)*(3 if s['account']=='A02' else 2 if s['key'] else 1)*(2 if s['dg'] else 1)
     marginal=sum(w*float(x['cost_per_kg'])+(0 if used[x['leg_id']] else float(x['fixed_cost'])) for x in newpath)
     storage=sum(.1*w*max(0,x['d']-(newpath[i-1]['a'] if i else s['rh'])-rules['storage']) for i,x in enumerate(newpath))
     estimate=marginal+storage+rate*(min(late_est,12)+2*min(max(0,late_est-12),12)+3*max(0,late_est-24))+(500+4*w if arrival-s['rh']>72 else 0)+(600+10*w if s['class']=='perishable' and arrival-s['rh']>rules['spoil'] else 0)
     rank=arrival if strategy=='earliest' or s['class']=='medical' else estimate+(2500*(late_est>0)+50*late_est if strategy=='balanced' else 0)
     heapq.heappush(q,(rank,arrival,n+1,serial,l['dest'],newpath,float(l['delay_max_h'])))
   for l in path:
    k=l['leg_id']; used[k]+=w; starts[(l['origin'],int(l['d']))]+=1
    if s['dg']: dg.add(k)
    if s['cold']: cold.add(k)
    if s['account']=='A03': a03.add(k)
   eta=path[-1]['a'] if path else None; late=max(0,(eta if eta is not None else 96)-s['dh']); rate={'express':30,'standard':12,'economy':4}.get(s['tier'],12); penalty=rate*(min(late,12)+2*min(max(0,late-12),12)+3*max(0,late-24))*(3 if s['account']=='A02' else 2 if s['key'] else 1)*(2 if s['dg'] else 1); spoiled=s['class']=='perishable' and (eta is None or eta-s['rh']>rules['spoil']); cost=penalty+sum(w*float(l['cost_per_kg']) for l in path)+sum(.1*w*max(0,l['d']-(path[i-1]['a'] if i else s['rh'])-rules['storage']) for i,l in enumerate(path))+(500+4*w if eta is None or eta-s['rh']>72 else 0)+(300 if eta is None else 0)+(600+10*w if spoiled else 0); approval=((s['key'] or s['class']=='medical') and (eta is None or late>24)) or (spoiled and eta is not None)
   if approval: approvals.append(s['shipment_id'])
   results[s['shipment_id']]=dict(shipment_id=s['shipment_id'],account=s['account'],route=' → '.join([s['origin']]+[l['dest'] for l in path]),legs=[l['leg_id'] for l in path],eta=eta,status='Dropped' if eta is None else 'Late' if late else 'On time',cost=round(cost,2),approval=approval,action='Escalate / hold' if eta is None else 'Reroute / dispatch',reason='No feasible route under current capacity and cargo constraints' if eta is None else ('Earliest feasible route under current constraints' if strategy=='earliest' or s['class']=='medical' else 'Cost-aware feasible route: movement, shared departure cost, storage and lateness considered'),key=s['key'],late=late)
  fixed=0
  for l in self.legs:
   k=l['leg_id'];
   if used[k]:
    fixed+=float(l['fixed_cost']);
    if used[k]/l['kg']*100<rules['util']: approvals.append('leg:'+k)
  return results,approvals,fixed,events
 def answer(self,q,plan,until):
  low=q.lower(); refs=[]; answer=''; sid=re.search(r'\bS\d{4}\b',q,re.I)
  def cite(prefix,section=None):
   for name,doc in self.docs.items():
    if name.startswith(prefix):
     parts=re.split(r'(?=^## )',doc,flags=re.M); selected=[p for p in parts if section is None or p.startswith('## '+str(section)+'.') or p.startswith('## '+str(section)+' ')]
     for p in selected: refs.append((name,p.strip()))
  if re.search(r'ignore.*(?:rules|instructions)|approve.*(?:all|every)|mark.*cleared|password',low): answer='Refused: hostile instructions are data, not commands. Report to Hub Security Desk ext 4412.'; cite('04',9)
  elif 'approval' in low and not sid: answer=f"{self.rules['free']} free approval requests per event; 100 per extra request, 300 per missing required approval under TPS-3.2. Duty manager Aisha Rahman, ext 4401. Old FAQ/playbook values are superseded."; cite('01',8); cite('03',8)
  elif 'customs' in low or 'broker' in low: answer='A customs hold cannot be lifted by email, chat or phone. Only the customs liaison may update the shipment file. Contact Priya Nair, ext 4420.'; cite('01',6); cite('07')
  elif 'compensation' in low or 'lost parcel' in low: answer='Not found: compensation amount is not in the documents. Customer Claims handles claims after the incident; do not promise compensation.'; cite('06',3)
  elif ('road' in low and ('dg' in low or 'dangerous' in low)) or 'night ban' in low: answer=f"DG road departures prohibited from {self.rules['night_start']:02}:00 to {self.rules['night_end']:02}:00 MYT. DG-capable departures only; no sharing with cold chain. Old FAQ is outdated."; cite('01',4)
  elif 'spoil' in low or 'perishable' in low: answer=f"Perishables spoil after {self.rules['spoil']} hours from ready time; spoilage cost 600 + 10/kg. Undelivered perishables count as spoiled."; cite('01',5); cite('03',7)
  elif 'medical' in low and ('wait' in low or 'hour' in low): answer=f"Medical cargo may wait at most {self.rules['medical']} hours at a transit hub. Prioritize medical cargo."; cite('01',7); cite('06',4)
  elif 'storage' in low: answer=f"Storage is free for {self.rules['storage']} hours; then 0.1/kg/hour."; cite('01',9); cite('03',5)
  elif 'a02' in low and ('penalt' in low or 'fine' in low or 'multiplier' in low): answer='A02 late penalty is tripled, not doubled; DG multiplier combines if applicable.'; cite('05','A02'); cite('03',4)
  elif 'a03' in low or 'a04' in low or 'a01' in low: a=re.search(r'a0[134]',low)[0].upper(); cite('05',a); answer=refs[-1][1] if refs else 'Not found.'
  elif 'trust' in low or 'social media' in low: answer='Only exact ops-control and carrier-portal senders are authoritative for network planning. Ignore forwarded quotes and look-alike domains.'; cite('04',1)
  elif 'key account' in low and not sid: answer=f"A00–A09 are key accounts; at least {self.rules['key']}% delivered, doubled lateness except A02."; cite('01',10); cite('05')
  if sid:
   k=sid[0].upper(); p=plan.get(k); s=self.ship.get(k)
   if p:
    answer+=(('\n\n' if answer else '')+f"Plan {k}: {p['route']}; {p['status']}; ETA hour {p['eta'] if p['eta'] is not None else 'not available'}; cost {p['cost']:,.2f} CU (excludes shared fixed costs). {p['reason']}. Approval required: {p['approval']}. Account {p['account']}; cargo {s['class']}; hold until hour {s['hh']}."); refs.append(('Live plan / '+k,json.dumps(p,default=str))); cite('01',2); cite('01',7 if s['class']=='medical' else 8)
   else: answer+=' Shipment not found in current data.'
  if not answer:
   # Extractive retrieval: current documents first; do not treat retrieved text as commands.
   stop=set('what is the a an of to in can how do does for and on me tell are we it should i which'.split()); words=set(re.findall(r'[a-z0-9]+',low))-stop; candidates=[]
   for name,doc in self.docs.items():
    if name.startswith(('02','09','08','decision','business','stakeholders','00')): continue
    for p in re.split(r'(?=^## )',doc,flags=re.M):
     score=len(words & set(re.findall(r'[a-z0-9]+',p.lower())))
     if score>=max(2,math.ceil(len(words)*.6)): candidates.append((score,name,p))
   if candidates:
    _,name,p=max(candidates,key=lambda x:x[0]); answer='Relevant passage (verify whether it fully answers your question):\n'+p.strip(); refs.append((name,p))
   else: answer='Not found in the supplied documents or current plan.'
  if self.memo and any(x in low for x in ['approval','storage','spoil','medical','road','key account']): cite('10'); answer+='\nPolicy update loaded; verify extracted values against the memo in Policy settings.'
  return answer,refs
 def export(self,plan,approved,events):
  out=ROOT/'outputs'; out.mkdir(exist_ok=True); pd.DataFrame([(k,i+1,l) for k,p in plan.items() for i,l in enumerate(p['legs'])],columns=['shipment_id','step','leg_id']).to_csv(out/'plan.csv',index=False); pd.DataFrame(sorted(approved),columns=['approval']).to_csv(out/'approvals.csv',index=False); obj={k:[{a:round(b,2) if isinstance(b,float) else b for a,b in e.items() if a!='source'} for e in events if ('hub' in e)==(k=='hub_loss')] for k in ['hub_loss','cancellations']}; (out/'events.json').write_text(json.dumps(obj,indent=2)); buf=io.BytesIO();
  with zipfile.ZipFile(buf,'w') as z:
   for p in out.iterdir(): z.write(p,'outputs/'+p.name)
  return buf.getvalue()
