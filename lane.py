"""Isolated intake/consent/review API model, separate database only."""
import sqlite3, json, secrets, time, hmac, re
from independent_state import State,digest,FIELDS,Held

NOTICE='owner-claim-v1'
class Lane:
 def __init__(self,path,reviewer):
    self.state=State(path);self.db=self.state.db;self.reviewer=reviewer
    self.db.executescript('''CREATE TABLE IF NOT EXISTS lane(id TEXT PRIMARY KEY, admission TEXT UNIQUE, capability TEXT, version INT, public TEXT, consent TEXT, approved TEXT, received INT); CREATE TABLE IF NOT EXISTS lane_events(id TEXT, version INT, event TEXT, actor TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP);''')
 def guard(self, fields):
    if set(fields)!=FIELDS or any(not isinstance(v,str) for v in fields.values()) or fields['provenance']!='applicant_submitted':raise Held('wrong projection')
    if not re.fullmatch('v[0-9]{3}', fields['village']) or not re.fullmatch('[a-z-]{2,50}',fields['category']):raise Held('invalid reference')
    for k,lim in {'name':120,'address':200,'description':600}.items():
      v=fields[k]
      if not 1<=len(v)<=lim or re.search(r'<|>|@|https?://|(?:\d[\s()+.-]*){7,}|[\x00-\x1F]',v):raise Held('invalid public text')
    return json.dumps(fields,ensure_ascii=False,sort_keys=True)
 def event(self,key,v,action,actor=None):self.db.execute('INSERT INTO lane_events(id,version,event,actor) VALUES(?,?,?,?)',(key,v,action,actor))
 def submit(self,admission,capability,fields,declared):
    if declared is not True or not re.fullmatch('[a-f0-9]{64}',admission) or not re.fullmatch('[a-f0-9]{64}',capability):raise Held('owner declaration required')
    raw=self.guard(fields); key=secrets.token_hex(16);cv=digest(capability)
    self.db.execute('BEGIN IMMEDIATE')
    try:
      old=self.db.execute('SELECT id,capability,public FROM lane WHERE admission=?',(admission,)).fetchone()
      if old:
        if not hmac.compare_digest(old[1],cv) or old[2]!=raw:raise Held('admission conflict')
        self.db.commit();return old[0]
      self.db.execute('INSERT INTO lane VALUES(?,?,?,?,?,?,?,?)',(key,admission,cv,1,raw,None,None,int(time.time())));self.event(key,1,'submitted');self.db.commit();return key
    except BaseException:self.db.rollback();raise
 def read(self,key):
    row=self.db.execute('SELECT capability,version,public,consent,approved,received FROM lane WHERE id=?',(key,)).fetchone()
    if not row:raise Held('unknown request')
    c,v,p,agree,r,ts=row;return c,v,json.loads(p),json.loads(agree) if agree else None,r,ts
 def change(self,key,fields,actor):
    if actor!=self.reviewer:raise Held('reviewer denied')
    raw=self.guard(fields);self.db.execute('BEGIN IMMEDIATE')
    try:
      _,v,p,_,approved,_=self.read(key)
      if approved is not None:raise Held('already approved; separate correction required')
      if fields!=p:
        self.db.execute('UPDATE lane SET version=?,public=?,consent=NULL,approved=NULL WHERE id=?',(v+1,raw,key));self.event(key,v+1,'edited_needs_fresh_consent','synthetic-reviewer');v+=1
      self.db.commit();return v
    except BaseException:self.db.rollback();raise
 def applicant_preview(self,key,capability):
    c,v,p,_,_,_=self.read(key)
    if not hmac.compare_digest(digest(capability),c):raise Held('applicant denied')
    return {'version':v,'digest':digest(p),'notice':NOTICE,'public':p}
 def consent(self,key,capability,version,proof,notice,yes):
    self.db.execute('BEGIN IMMEDIATE')
    try:
      c,v,p,old,approved,_=self.read(key)
      if approved is not None or yes is not True or notice!=NOTICE or not hmac.compare_digest(digest(capability),c) or version!=v or proof!=digest(p):raise Held('owner consent invalid or stale')
      if old is None:
        self.db.execute('UPDATE lane SET consent=? WHERE id=?',(json.dumps({'notice':notice,'version':v,'digest':proof,'at':int(time.time())}),key));self.event(key,v,'applicant_consented')
      self.db.commit();return v
    except BaseException:self.db.rollback();raise
 def approval(self,key,actor,version,proof):
    if actor!=self.reviewer:raise Held('reviewer denied')
    self.db.execute('BEGIN IMMEDIATE')
    try:
      _,v,p,agree,approved,received=self.read(key)
      if not agree or v!=version or agree['version']!=v or proof!=agree['digest'] or proof!=digest(p):raise Held('fresh consent needed for exact preview')
      op=digest(['publication-v1',key,proof]); prior=self.state.read(op)
      if approved is None:
        self.db.execute('UPDATE lane SET approved=? WHERE id=?',(op,key));self.event(key,v,'reviewer_approved','synthetic-reviewer')
        self.db.execute('INSERT INTO commands(k,source,binding,public,phase) VALUES(?,?,?,?,?)',(op,key,proof,json.dumps(p,ensure_ascii=False),'queued'));self.state.phase(op,'queued')
      elif approved!=op or not prior:raise Held('approval state mismatch')
      self.db.commit();return op
    except BaseException:self.db.rollback();raise
 def load(self,key):
    _,v,p,agree,approved,received=self.read(key)
    return {'opaque':key,'when':received,'approved':bool(approved),'owner_consent':bool(agree),'exact_preview_digest':agree['digest'] if agree else None,'public':p}
