"""Local external state model. Source adapter must be separately authorized."""
import hashlib,json,re,sqlite3
import fcntl, os
from contextlib import contextmanager
FIELDS={'name','description','address','category','village','provenance'}
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
class Held(Exception):pass
class State:
 def __init__(self,filename):
    self.filename=filename
    self.db=sqlite3.connect(filename,isolation_level=None)
    self.db.executescript('''CREATE TABLE IF NOT EXISTS commands(k TEXT PRIMARY KEY, source TEXT UNIQUE, binding TEXT, public TEXT, phase TEXT, tries INT default 0, reason TEXT, intent TEXT); CREATE TABLE IF NOT EXISTS audit(k TEXT, phase TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP);''')
 def read(self,k):return self.db.execute('SELECT source,binding,public,phase,tries,reason,intent FROM commands WHERE k=?',(k,)).fetchone()
 def phase(self,k,phase,reason=None):
    self.db.execute('UPDATE commands SET phase=?,reason=? WHERE k=?',(phase,reason,k));self.db.execute('INSERT INTO audit(k,phase) VALUES(?,?)',(k,phase))
 def observe(self,source,cutoff):
    # Do not accept old approval, row status alone, or a raw request payload.
    if set(source)!={'opaque','when','approved','owner_consent','exact_preview_digest','public'} or source['approved'] is not True or source['owner_consent'] is not True or source['when']<cutoff:raise Held('approval not eligible')
    p=source['public'];binding=digest(p)
    if set(p)!=FIELDS or any(not isinstance(v,str) for v in p.values()) or p['provenance']!='applicant_submitted' or source['exact_preview_digest']!=binding:raise Held('public version not approved')
    for f in ('name','description','address'):
        if not p[f].strip() or re.search(r'<|>|@|https?://|(?:\d[\s()+.-]*){7,}',p[f]):raise Held('unsafe public field')
    k=digest(['publication-v1',source['opaque'],binding]);self.db.execute('BEGIN IMMEDIATE')
    try:
        existing=self.db.execute('SELECT k,binding FROM commands WHERE source=?',(source['opaque'],)).fetchone()
        if existing:
            if existing!=(k,binding):raise Held('reviewed version changed')
        else:
            self.db.execute('INSERT INTO commands(k,source,binding,public,phase) VALUES(?,?,?,?,?)',(k,source['opaque'],binding,json.dumps(p,ensure_ascii=False),'queued'));self.phase(k,'queued')
        self.db.commit();return k
    except BaseException:self.db.rollback();raise
 @contextmanager
 def lock(self):
    # This deliberately supports one independent private host. Distributed ephemeral runners require different locking/storage.
    fd=os.open(str(self.filename)+'.lock',os.O_CREAT|os.O_RDWR,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)
 def attempt(self,k,load,prepare,land,verify):
    with self.lock():return self._attempt(k,load,prepare,land,verify)
 def _attempt(self,k,load,prepare,land,verify):
    self.db.execute('BEGIN IMMEDIATE')
    try:
        source,binding,p,status,tries,_,intent=self.read(k);p=json.loads(p)
        if status=='verified':self.db.commit();return status
        if tries>=5:raise Held('retry limit')
        cur=load(source)
        if not cur or cur.get('approved') is not True or cur.get('owner_consent') is not True or cur.get('exact_preview_digest')!=binding or digest(cur.get('public'))!=binding:raise Held('approval revoked or changed')
        if not intent:
            intent=json.dumps(prepare(p),sort_keys=True);self.db.execute('UPDATE commands SET intent=? WHERE k=?',(intent,k))
        self.db.execute('UPDATE commands SET tries=tries+1 WHERE k=?',(k,)); self.phase(k,'publishing');self.db.commit()
    except BaseException:self.db.rollback();raise
    try:
        d=json.loads(intent);land(d)
        evidence=verify(d)
        if evidence!={'commit':d['commit'],'catalogue':True,'search':True,'profile':True}:raise Held('served verification incomplete')
    except (OSError,Held) as err:
        with self.db:self.phase(k,'retry', 'connection' if isinstance(err,OSError) else 'verification')
        return 'retry'
    with self.db:self.phase(k,'verified')
    return 'verified'
