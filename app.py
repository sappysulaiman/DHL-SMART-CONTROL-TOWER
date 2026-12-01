import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import time, zipfile, io, hashlib
from pathlib import Path
from engine import ROOT
from v3 import Tower, policy_changes
from governance import answer, QUESTIONS, CARDS, AUTONOMY, ISSUES
import json
from v2 import INITIAL, total, validate
from datetime import datetime
st.set_page_config(page_title='DHL Smart Control Tower',page_icon='📦',layout='wide')
st.markdown("""<style>
.stApp {background:#f5f6f8;color:#20252c} [data-testid="stSidebar"] {background:#fff3c4;border-right:1px solid #e5d79d} [data-testid="stSidebar"] label {font-weight:600} .block-container{padding-top:2rem;max-width:1500px} .banner{background:#ffcc00;color:#d40511;padding:22px 26px;border-radius:12px;font-size:28px;font-weight:900;letter-spacing:-.6px;border-bottom:5px solid #d40511} .banner small{display:block;color:#39332a;font-size:13px;letter-spacing:1px;font-weight:600;margin-top:5px} [data-testid="stMetric"]{background:white;border:1px solid #e1e4e8;border-radius:12px;padding:16px;box-shadow:0 2px 5px #00000008} .stButton button{border-radius:8px;font-weight:600} h1,h2,h3{letter-spacing:-.5px} [data-testid="stDataFrame"]{border-radius:10px} </style><div class="banner">DHL | SMART CONTROL TOWER <small>REGIONAL NETWORK CONTROL • V3.1 • OPERATIONS INTELLIGENCE</small></div>""",unsafe_allow_html=True)
for k,v in dict(extra={},clock=96,playing=False,approved=set(),rejected=set(),chat=[],overrides={},history=[],strategy="Balanced",policy_review=[]).items():
 if k not in st.session_state: st.session_state[k]=v
ss=st.session_state
@st.cache_resource(show_spinner=False)
def load(extra): return Tower(extra)
@st.cache_data(show_spinner=False)
def compute(extra,clock,overrides,strategy):
 t=Tower(extra); changes,_=policy_changes(t); t.rules.update(changes if clock>=8 else INITIAL); t.rules.update(overrides)
 base=t.plan(clock,'earliest'); opt=t.plan(clock,'cost') if strategy!='Service first' else base
 if strategy=='Balanced':
  # Preserve service performance rather than claim savings at the expense of delivery.
  count=lambda result:sum(p['status']=='On time' for p in result[0].values())
  candidate=t.plan(clock,'balanced')
  chosen=min([x for x in (base,opt,candidate) if count(x)>=count(base)],key=lambda x:total(*x[:3],t.rules))
 else: chosen=opt
 return chosen,base,opt
with st.sidebar:
 st.caption('DHL APSSC × MMU • Hour 5 release at 3 PM')
 st.markdown('### Operations')
 page=st.radio('Navigation',['Live inbox','How it was processed','Network and impact','Actions','Ask the Tower','Business & Governance'],key='nav')
 with st.expander('Import new data / 3 PM release'):
  files=st.file_uploader('ZIP, EML, CSV or MD',type=['zip','eml','csv','md'],accept_multiple_files=True)
  pasted=st.text_area('Or paste complete email headers and body')
  if st.button('Process new files'):
   for f in files:
    if f.name.endswith('.zip'):
     with zipfile.ZipFile(io.BytesIO(f.getvalue())) as z:
      for n in z.namelist():
       if n.lower().endswith(('.eml','.md','.csv')): ss.extra[Path(n).name]=z.read(n)
    else: ss.extra[f.name]=f.getvalue()
   if pasted: ss.extra['live_'+hashlib.sha256(pasted.encode()).hexdigest()[:10]+'.eml']=pasted.encode()
   ss.playing=False; ss.clock=96; ss.pop('export',None); ss.overrides={}; ss.approved=set(); ss.rejected=set(); ss.history.append({'time':datetime.now().isoformat(timespec='seconds'),'item':'Data import','decision':'Replan; previous approvals cleared'}); st.rerun()
 t=load(ss.extra)
 changes,evidence=policy_changes(t)
 ss.strategy=st.selectbox('Planning objective',['Balanced','Service first','Cost first'])
 with st.expander('Policy settings / current values'):
  st.write('Memo loaded' if t.memo else 'Initial handbook 3.2')
  if t.memo:
   st.dataframe(pd.DataFrame([{'Rule':k,'Initial':INITIAL[k],'Current':ss.overrides.get(k,changes.get(k,t.rules[k]))} for k in INITIAL]),hide_index=True)
   st.write('Automatically detected changes',evidence); st.markdown(t.memo); st.warning('Confirm all four changes against the memo. Unrecognized values need manual entry.')
  with st.form('policy'):
   vals={k:st.number_input(k,value=int(ss.overrides.get(k,changes.get(k,v))),min_value=0) for k,v in t.rules.items()}
   if st.form_submit_button('Apply verified policy values'): ss.overrides=vals; ss.approved=set(); ss.rejected=set(); ss.pop('export',None); st.rerun()
 st.caption(f'{len(t.ship):,} valid shipments • {len(t.legs)} departures • {len(t.mail)} emails')
 st.caption(f'{len(t.rejected)} invalid shipment rows excluded')
if "next_clock" in ss: ss.clock=ss.pop("next_clock")
clock=st.slider('Simulation time (hours from 1 Dec 00:00 MYT)',0,96,key='clock')
with st.spinner('Recalculating shipment plan…'):
 (plan,required,fixed,events),baseline,optimized=compute(ss.extra,clock,ss.overrides,ss.strategy)
# use separate instance for policy-sensitive answers
answer_t=Tower(ss.extra); answer_t.rules.update(changes if clock>=8 else INITIAL); answer_t.rules.update(ss.overrides)
_,logs=t.events(clock); mails=[m for m in t.mail if m['hour']<=clock]; df=pd.DataFrame(plan.values()); rules=answer_t.rules
signature=hashlib.sha256(repr((clock,ss.strategy,ss.overrides,sorted(ss.extra),[(k,p['legs']) for k,p in plan.items()])).encode()).hexdigest()
if ss.get('plan_signature')!=signature:
 ss.pop('export',None)
 if ss.get('plan_signature') and (ss.approved or ss.rejected):
  ss.history.append({'time':datetime.now().isoformat(timespec='seconds'),'item':'Plan changed','decision':'Previous decisions cleared; review current plan'})
  ss.approved=set(); ss.rejected=set()
 ss.plan_signature=signature
accepted=ss.approved.intersection(required); cost=df.cost.sum()+fixed+max(0,len(accepted)-rules['free'])*100+300*len(set(required)-accepted)
st.sidebar.metric('Free approvals remaining',max(0,rules['free']-len(accepted)))
errors,warnings=validate(answer_t,plan,required,accepted,events)
st.sidebar.caption(f'Validation: {len(errors)} hard-rule issues • {len(warnings)} warnings')
if st.sidebar.button('Export plan, approvals & events'):
 if errors: st.sidebar.error('Export blocked: hard-rule violations. See Actions.')
 else: ss.export=t.export(plan,accepted,events)
if 'export' in ss: st.sidebar.download_button('Download outputs ZIP',ss.export,'outputs.zip')
if page=='Live inbox':
 k1,k2,k3,k4=st.columns(4); k1.metric('Emails received',len(mails)); k2.metric('Trusted',sum(m['trust']=='Trusted' for m in mails)); k3.metric('Suspicious',sum(m['trust']=='Suspicious' for m in mails)); k4.metric('Disruption windows',len(events))
 st.header('Live inbox'); st.caption('01 / LIVE INTELLIGENCE • chronological notice stream'); a,b,c,d=st.columns(4)
 if a.button('▶ Play'): ss.playing=True
 if b.button('⏸ Pause'): ss.playing=False
 if c.button('Restart playback'): ss.playing=True; ss.next_clock=0; st.rerun()
 speed=d.selectbox('Playback speed',[1,2,5,10,30],index=2)
 st.progress(len(mails)/max(1,len(t.mail)),text=f'{len(mails)} of {len(t.mail)} emails received')
 st.subheader('Browse all emails by category and priority')
 scope=st.radio('Inbox scope',['All 142+ archived emails','Received by simulation hour'],horizontal=True)
 pool=t.mail if scope.startswith('All') else mails
 cats=st.selectbox('Category',['All categories']+sorted({m['category'] for m in pool}))
 priority=st.selectbox('Priority',['All priorities']+sorted({m['priority'] for m in pool}))
 trusts=st.multiselect('Trust',['Trusted','Ignored','Suspicious'])
 search=st.text_input('Search email ID, subject or body')
 filtered=[m for m in pool if (cats=='All categories' or m['category']==cats) and (priority=='All priorities' or m['priority']==priority) and (not trusts or m['trust'] in trusts) and search.lower() in (m['id']+' '+m['subject']+' '+m['body']).lower()]
 st.caption(f'{len(filtered)} matching emails / {len(t.mail)} total. Archived future emails do not affect the live plan.')
 st.dataframe(pd.DataFrame([dict(ID=m['id'],Hour=m['hour'],Subject=m['subject'],Category=m['category'],Priority=m['priority'],Trust=m['trust'],Hub=', '.join(m['hubs']),Shipment=', '.join(m['shipments']),Account=', '.join(m['accounts'])) for m in filtered]),hide_index=True,use_container_width=True)
 if filtered:
  mid=st.selectbox('Open individual email',[m['id'] for m in filtered],format_func=lambda k:k+' — '+next(m['subject'] for m in filtered if m['id']==k)); m=next(m for m in filtered if m['id']==mid)
  st.subheader(m['subject']); st.caption(m['sender']+' | '+m['priority']+' | '+m['trust']); st.text(m['body']); st.write(m['reason'])
  if m['category'] in ('Customer / internal question','Safety / compliance'):
   medical=any(t.ship.get(k,{}).get('class')=='medical' for k in m['shipments']) or 'medical' in m['body'].lower(); key=any(t.ship.get(k,{}).get('key') for k in m['shipments']) or any(a in [f'A{i:02}' for i in range(10)] for a in m['accounts']); mins=15 if medical else 30 if key else 120
   st.info(f'CCS-2.0 §1 acknowledgement target: {mins} minutes; due simulation hour {m["hour"]+mins/60:.2f}. Response status not recorded.')
  if mid in logs: st.write('Processing history',logs[mid]['changes'])
  else: st.info('Not yet received at the selected simulation hour.')
if page=='How it was processed':
 st.header('Email processing audit'); st.caption('02 / TRACEABILITY • source, facts, rule and operational effect')
 if mails:
  mid=st.selectbox('Open email',[m['id'] for m in mails],key='email_select',format_func=lambda k:next(m['subject'] for m in mails if m['id']==k)); m=next(m for m in mails if m['id']==mid); log=logs[mid]; st.subheader(m['subject']); st.write(m['sender'],m['trust'],m['reason']); st.code(m['body'],language=None); st.json({k:m[k] for k in ['category','hubs','shipments','accounts','urgency']}); st.write('Rules matched',log['rules']); st.write('Changes',log['changes']); st.dataframe(pd.DataFrame(log['events']));
  with st.expander('Source passages — NHT-1.4'): st.markdown(t.docs['04_notice_handling_and_source_trust.md'])
  if m['category'] in ('Customer / internal question','Safety / compliance') or m['id'].startswith('E') and m['trust']!='Suspicious':
   ans,refs=answer(answer_t,m['subject']+' '+m['body'],plan,clock); st.subheader('Draft reply (review before sending)'); st.write(ans); 
   for name,p in refs:
    with st.expander(name): st.text(p)
  if m['trust']=='Suspicious': st.error('Refused. Escalate to Hub Security Desk ext 4412.')
 else: st.info('No emails yet. Advance the simulation time.')
if page=='Network and impact':
 st.header('Network and impact'); st.caption('03 / NETWORK COMMAND • projected delivery and financial exposure'); cols=st.columns(5); cols[0].metric('Shipments',len(df)); cols[1].metric('On time',int((df.status=='On time').sum())); cols[2].metric('Late / dropped',int((df.status!='On time').sum())); cols[3].metric('Projected cost CU',f'{cost:,.0f}'); cols[4].metric('Approval requests needed',len(required)); active=[e for e in events if e['from_h']<=clock<e['to_h']]; coords=dict(KUL=(3.14,101.69),PEN=(5.3,100.27),SIN=(1.36,103.99),BKK=(13.69,100.75),JKT=(-6.26,106.89),MNL=(14.51,121.02),HKG=(22.31,113.92),TPE=(25.08,121.23),SGN=(10.82,106.65),HAN=(21.22,105.8),DAC=(23.84,90.4),BOM=(19.09,72.87),DEL=(28.56,77.1),CGK=(-6.13,106.65),SUB=(-7.38,112.79),CEB=(10.31,123.98)); fig=go.Figure()
 for x,y in set((l['origin'],l['dest']) for l in t.legs):
  if x in coords and y in coords: fig.add_trace(go.Scattergeo(lat=[coords[x][0],coords[y][0]],lon=[coords[x][1],coords[y][1]],mode='lines',line=dict(width=.6,color='#c5c5c5'),showlegend=False,hoverinfo='skip'))
 for e in active:
  if 'origin' in e:
   x,y=e['origin'],e['dest']; fig.add_trace(go.Scattergeo(lat=[coords[x][0],coords[y][0]],lon=[coords[x][1],coords[y][1]],mode='lines',line=dict(width=3,color='red'),name=e['source']))
 fig.add_trace(go.Scattergeo(lat=[coords[h['code']][0] for h in t.hubs],lon=[coords[h['code']][1] for h in t.hubs],text=[h['code'] for h in t.hubs],mode='markers+text',marker=dict(size=12,color=['red' if any(e.get('hub')==h['code'] for e in active) else 'green' for h in t.hubs]),textposition='top center',showlegend=False)); fig.update_geos(fitbounds='locations',showland=True); fig.update_layout(height=460,margin=dict(l=0,r=0,t=0,b=0)); st.plotly_chart(fig,use_container_width=True); st.subheader('Financial comparison'); bcost=total(*baseline[:3],rules); ocost=total(plan,required,fixed,rules); x,y,z=st.columns(3); x.metric('Earliest-arrival baseline CU',f'{bcost:,.0f}'); y.metric('Selected scenario CU',f'{ocost:,.0f}'); z.metric('Scenario difference CU',f'{bcost-ocost:,.0f}'); st.caption('Modelled comparison under identical notices; assumes all required approvals requested. Not realized savings.'); st.dataframe(pd.DataFrame([{'Scenario':name,'On time':sum(p['status']=="On time" for p in result[0].values()),'Delivered':sum(bool(p['legs']) for p in result[0].values()),'Required approvals':len(result[1])} for name,result in [('Earliest arrival',baseline),('Selected plan',(plan,required,fixed,events))]]),hide_index=True); st.subheader('Active disruptions at selected hour'); st.dataframe(pd.DataFrame(active)); st.subheader('All known disruption windows'); st.dataframe(pd.DataFrame(events));
 if events:
  source_id=st.selectbox('Find the source email',sorted({e['source'] for e in events})); source_mail=next((m for m in mails if m['id']==source_id),None)
  if source_mail:
   with st.expander('Open source email '+source_id): st.write(source_mail['subject']); st.text(source_mail['body'])
 st.subheader('Key account exposure'); key=df[df.key].groupby('account').status.value_counts().unstack(fill_value=0); key['Delivered %']=100*(1-key.get('Dropped',0)/key.sum(axis=1)); st.dataframe(key); st.subheader('Financial exposure by account (shipment-level costs only)'); st.dataframe(df.groupby('account').agg(shipments=('shipment_id','count'),projected_cost=('cost','sum'),late_hours=('late','sum'))); st.subheader('Data quality exceptions'); st.dataframe(pd.DataFrame(t.rejected),hide_index=True); st.caption('Invalid records require Network Control review (4400); no guessed destinations.'); st.subheader('At-risk shipments'); st.dataframe(df[df.status!='On time'].drop(columns=['legs']),hide_index=True)
if page=='Actions':
 st.header('Actions and approvals'); st.caption('04 / DECISION DESK • human authorization and audit history'); st.write(f'{len(accepted)} accepted approval requests / {rules["free"]} free; {len(required)} required. Additional request cost: 100 CU.'); st.caption('NOH-3.2 §8 • TPS-3.2 §8 • Duty manager Aisha Rahman ext 4401')
 sid=st.selectbox('Search shipment or required departure approval',list(plan)+[k for k in required if k.startswith('leg:')]); p=plan.get(sid)
 if p:
  st.json(p); st.write('Route constraints: NOH-3.2 §1–10; KAC-2026; TPS-3.2.'); st.dataframe(pd.DataFrame([l for l in t.legs if l['leg_id'] in p['legs']]))
 else: st.write('Thinly loaded departure — approval required under NOH §8')
 a,b=st.columns(2)
 if a.button('Request approval (not authorization)', disabled=sid not in required):
  ss.pop('export',None); ss.approved.add(sid); ss.rejected.discard(sid); ss.history.append({'time':datetime.now().isoformat(timespec='seconds'),'item':sid,'decision':'Approval requested (not granted)','hour':clock,'cost':p['cost'] if p else None}); st.rerun()
 if b.button('Reject action'):
  ss.pop('export',None); ss.rejected.add(sid); ss.approved.discard(sid); ss.history.append({'time':datetime.now().isoformat(timespec='seconds'),'item':sid,'decision':'Rejected','hour':clock,'cost':p['cost'] if p else None}); st.rerun()
 st.write('Decision:', 'Requested' if sid in ss.approved else 'Rejected' if sid in ss.rejected else 'Pending')
 st.dataframe(df.assign(decision=df.shipment_id.map(lambda x:'Requested' if x in ss.approved else 'Rejected' if x in ss.rejected else 'Pending')).drop(columns=['legs']),hide_index=True)
 st.subheader('Required approvals queue'); st.dataframe(pd.DataFrame([{'Item':k,'Status':'Requested' if k in accepted else 'Rejected' if k in ss.rejected else 'Pending','Escalation':'Duty manager ext 4401'} for k in required]),hide_index=True); st.subheader('Decision history'); st.dataframe(pd.DataFrame(ss.history),hide_index=True); st.download_button('Save decision history',pd.DataFrame(ss.history).to_csv(index=False),'decision_history.csv'); st.info('Requests are not granted authorizations. This prototype cannot publish or dispatch.'); st.subheader('Export validation'); st.write(f'{len(errors)} hard-rule violations found by local checks'); st.write(errors or ['No checked hard-rule violations']); st.write(warnings or ['No warnings']); st.caption('Local validation is not the organizer hidden checker. Rejected recommendations remain proposed routes, not executed dispatches.')
if page=='Ask the Tower':
 st.header('Ask the Tower'); st.caption('05 / KNOWLEDGE DESK • current policy and source evidence'); st.caption('Grounded answers from DHL documents and the live plan. No external AI service required.')
 question=st.selectbox('Suggested customer and operational questions',QUESTIONS)
 if st.button('Answer selected question'):
  a,refs=answer(answer_t,question,plan,clock); ss.chat.append((question,a,refs)); st.rerun()
 with st.expander('Document library'):
  doc=st.selectbox('Source',list(t.docs)); st.markdown(t.docs[doc])
if page=='Business & Governance':
 st.header('Business & Governance'); st.caption('Proposed BA rulings — human confirmation required')
 a,b,c=st.tabs(['Value case','Decision playbook','Autonomy & issues'])
 with a:
  mins=st.radio('Manual minutes per email',[9,14],horizontal=True); reduction=st.slider('Assumed time reduction %',0,100,80); avoid=st.slider('Assumed avoidable fines %',15.,30.,22.5); months=st.number_input('Pilot months',1,10,3); frequency=st.number_input('Events per year',1,10,2)
  labor=140*mins/60*38*reduction/100; gross=2100000*avoid/100+labor; pilot=14000*months; annual=gross*frequency-24000-frequency*.56
  st.metric('Estimated gross savings / event CU',f'{gross:,.2f}'); st.write(f'Range: {315000+labor:,.2f}–{630000+labor:,.2f} CU; pilot {pilot:,.0f} CU; annual net operating benefit {annual:,.2f} CU; illustrative payback after launch {12*pilot/annual:.2f} months.' if annual>0 else 'No positive payback.'); st.caption('Business context §§2–4. Assumptions, not measured savings. Avoidable fines are the largest uncertainty. CU not confirmed as RM.')
  st.write('KPIs: email handling time, interpretation error rate, ≥85% delivery per key account. Risks: unverified fine savings, incorrect notices, data exposure. Mitigate with pilot measurement, human review and DHL-approved local processing. Training target ≤15 minutes.')
 with b:
  for i,row in enumerate(CARDS):
   with st.expander(f'Card {i+1}: {row[0]}'):
    text,refs=answer(answer_t,f'Decision card {i+1}',plan,clock); st.write(text)
  st.info('PUM-4 changes cards 1 and 5; card 4 cost changes. Notify Network Control, Finance, duty manager and account managers. Recompute plans and update value assumptions.')
 with c:
  st.dataframe(pd.DataFrame(AUTONOMY,columns=['Action','Level','Owner']),hide_index=True); st.dataframe(pd.DataFrame(ISSUES,columns=['Issue','Source','Ruling','Owner']),hide_index=True); st.warning('No external dispatch, customer messaging, customs edits or compensation authorization is enabled. Never automate compensation promises without Claims authorization.')
# Chat is docked on every page
st.divider(); st.subheader('Ask the Tower')
for q,a,refs in ss.chat:
 with st.chat_message('user'): st.write(q)
 with st.chat_message('assistant'):
  st.write(a)
  for name,p in refs:
   with st.expander(name): st.text(p)
with st.expander('💬 Open Ask the Tower — suggested questions',expanded=page=='Ask the Tower'):
 topic=st.radio('Question category',['All','Decision cards','Policies & customers','Business & governance'],horizontal=True,key='dock_topic')
 options=[q for q in QUESTIONS if topic=='All' or (topic=='Decision cards' and q.startswith('Decision card')) or (topic=='Policies & customers' and q in QUESTIONS[:17]) or (topic=='Business & governance' and q in QUESTIONS[-3:])]
 chosen=st.selectbox('Choose a question',options,key='dock_question')
 if st.button('Ask selected question',key='dock_ask'):
  a,refs=answer(answer_t,chosen,plan,clock); ss.chat.append((chosen,a,refs)); st.rerun()
with st.form('chat',clear_on_submit=True):
 q=st.text_input('Ask about a shipment, rule, or policy'); send=st.form_submit_button('Ask')
 if send and q.strip():
  a,refs=answer(answer_t,q,plan,clock); ss.chat.append((q,a,refs)); st.rerun()
if ss.playing and clock<96:
 time.sleep(max(.2,1/(speed if page=='Live inbox' else 5))); ss.next_clock=min(96,clock+1); st.rerun()
