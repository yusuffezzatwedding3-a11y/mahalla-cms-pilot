"""Disposable Render synthetic publisher. It serves only its own staging origin."""
from html import escape
import json
from independent_state import digest,Held
class Publisher:
 def __init__(self,lane,fetch):
    self.lane=lane;self.db=lane.db;self.fetch=fetch
    self.db.executescript('CREATE TABLE IF NOT EXISTS stage_artifacts(op TEXT NOT NULL, path TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(op,path));')
 def prepare(self,p):
    op=self.op
    suffix=op[:32]; profile=f'/fixture/{suffix}/index.html'; catalogue=f'/fixture/{suffix}/catalogue.json'; search=f'/fixture/{suffix}/search.json'
    text={profile:'<!doctype html><meta charset="utf-8"><h1>'+escape(p['name'])+'</h1><p>'+escape(p['description'])+'</p>',catalogue:json.dumps(p,ensure_ascii=False),search:json.dumps({'records':[{'name':p['name'],'href':profile}]},ensure_ascii=False)}
    search_page=f'/fixture/{suffix}/search.html'
    text[search_page]='<!doctype html><meta charset="utf-8"><title>بحث تجريبي</title><label>اسم النشاط <input id="q"></label><ul id="results"></ul><script>fetch("search.json").then(r=>r.json()).then(d=>{let q=document.getElementById("q"),out=document.getElementById("results");q.oninput=()=>{out.replaceChildren();for(const r of d.records){if(q.value.trim()&&r.name.includes(q.value.trim())){const li=document.createElement("li"),a=document.createElement("a");a.href=r.href;a.textContent=r.name;li.append(a);out.append(li)}}}})</script>'
    return {'commit':digest(text),'artifacts':text,'search':search,'profile':profile,'catalogue':catalogue,'search_page':search_page}
 def land(self,plan):
    self.db.execute('BEGIN IMMEDIATE')
    try:
      for k,v in plan['artifacts'].items():
        self.db.execute('INSERT INTO stage_artifacts VALUES(?,?,?) ON CONFLICT DO NOTHING',(self.op,k,v));got=self.db.execute('SELECT body FROM stage_artifacts WHERE op=? AND path=?',(self.op,k)).fetchone()
        if got!=(v,):raise Held('staging artifact differs')
      self.db.commit()
    except BaseException:self.db.rollback();raise
 def verify(self,plan):
    outcome={'commit':plan['commit']}
    for role in ('catalogue','search','profile'):
      path=plan[role];outcome[role]=self.fetch(path)==plan['artifacts'][path]
    return outcome
 def run_once(self):
    row=self.db.execute("SELECT k FROM commands WHERE phase IN ('queued','retry','publishing') AND tries<5 ORDER BY k LIMIT 1").fetchone()
    if row:
      self.op=row[0]; return self.lane.state.attempt(self.op,self.lane.load,self.prepare,self.land,self.verify)
