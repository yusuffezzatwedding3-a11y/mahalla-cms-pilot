"""Loopback-only form and review UI over the independent lane. Synthetic identities."""
import secrets,json,sys,hmac,base64
from http.server import HTTPServer,BaseHTTPRequestHandler
from lane import Lane, Held
from urllib.parse import urlsplit

page='''<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>المسار التجريبي | دليل المحلة</title><style>body{font:17px system-ui;color:#104638;background:#edf4f1;margin:0}main{max-width:540px;margin:auto;padding:19px}section{background:#fff;padding:16px;border-radius:12px}[hidden]{display:none!important}label{display:block;margin:8px 0}input:not([type=checkbox]),textarea{box-sizing:border-box;width:100%;height:43px;font:inherit;border:1px solid #72938a;border-radius:4px}button{font:inherit;min-height:44px;padding:8px;background:#12664e;color:white;border:0;border-radius:6px;margin:8px 0}pre{font:inherit;white-space:pre-wrap;background:#f0f3ef;padding:10px}</style><main><p>دليل المحلة • بيئة معزولة</p><section><h1 id="title"></h1><p id="note"></p><div id="fields"></div><label id="confirmLabel"><input type="checkbox" id="confirm"> <span id="confirmText"></span></label><button id="action"></button><pre id="shown" hidden></pre><p id="status" role="status"></p></section></main><script>
const $=id=>document.getElementById(id), q=new URLSearchParams(location.hash.slice(1)), id=q.get('id');
const route=location.pathname;let receipt=null,body=null;
function fuel(){return Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,'0')).join('')}
async function api(path,p={}){const h={'Content-Type':'application/json'};if(route==='/review')h['X-Staging-Reviewer']=sessionStorage.getItem('fixture-reviewer');const resp=await fetch('/api/'+path,{method:'POST',headers:h,body:JSON.stringify(p)});const j=await resp.json();if(!resp.ok){$('status').textContent=j.error;return null}return j}
const editable={name:'اسم النشاط',address:'العنوان العام',description:'الوصف العام',category:'القطاع',village:'القرية'};
function inputs(initial){for(const [k,l] of Object.entries(editable)){const label=document.createElement('label'),field=document.createElement('input');label.textContent=l;field.id=k;field.value=initial[k]||'';label.append(field);$('fields').append(label);field.oninput=()=>{$('shown').hidden=true;receipt=null}}}
function fields(){return Object.fromEntries([...Object.keys(editable).map(k=>[k,$(k).value]),['provenance','applicant_submitted']])}
function show(r){$('shown').innerText=Object.keys(editable).map(k=>r.public[k]).join('\\n')+'\\nبيانات مقدّمة على أنها من صاحب النشاط · غير موثّقة';$('shown').hidden=false;receipt=r}
async function start(){
if(route==='/'){ $('title').textContent='أضف نشاطك';$('note').textContent='الطلب الجديد منفصل عن الطلبات القديمة.';$('confirmText').textContent='أصرّح أنني صاحب النشاط';$('action').textContent='احفظ الطلب للمعاينة';inputs({category:'financial-services',village:'v041'});$('action').onclick=async()=>{if(!body)body={admission:fuel(),cap:fuel(),fields:fields(),declared:$('confirm').checked};let j=await api('submit',body);if(!j){body=null;return}sessionStorage.setItem('receipt-'+j.id,body.cap);location.href='/consent#id='+j.id};return}
if(route==='/consent'){$('title').textContent='وافق على النسخة العامة';$('note').textContent='قد تظهر هذه البيانات في الدليل دون توثيق مستقل. موافقتك تخص النسخة المعروضة فقط.';$('confirmText').textContent='أوافق على نشر هذه النسخة المحددة';$('action').textContent='حفظ موافقتي';const cap=sessionStorage.getItem('receipt-'+id);const r=await api('applicant-preview',{id,cap});if(!r)return;show(r);$('action').onclick=async()=>{const j=await api('consent',{id,cap,version:receipt.version,hash:receipt.digest,notice:receipt.notice,yes:$('confirm').checked});if(j)$('status').textContent='تم حفظ موافقتك على هذه النسخة.'};return}
$('title').textContent='مراجعة النسخة العامة';$('note').textContent='لو غيّرت البيانات، لازم صاحب النشاط يوافق على النسخة الجديدة.';$('confirmLabel').hidden=true;$('action').textContent='اعتماد النسخة وإرسالها للنشر';const r=await api('review-preview',{id});if(!r)return;inputs(r.public);show(r);const e=document.createElement('button');e.id='edit';e.textContent='حفظ التعديل للموافقة الجديدة';$('action').before(e);e.onclick=async()=>{const j=await api('edit',{id,fields:fields()});if(j){$('status').textContent='بانتظار موافقة صاحب النشاط';$('action').disabled=true;$('status').scrollIntoView({block:'center'})}};$('action').onclick=async()=>{if(!receipt){$('status').textContent='أعد المعاينة أولاً';return}const j=await api('approve',{id,version:receipt.version,hash:receipt.digest});if(j){$('status').textContent='تمت الموافقة؛ في انتظار النشر.';let n=0;const t=setInterval(async()=>{if(++n>20)return clearInterval(t);const s=await api('review-status',{id});if(s&&s.phase==='verified'){$('status').textContent='تم النشر في بيئة الاختبار بعد التحقق.';clearInterval(t)}},1500)}};
}
start();</script>'''
def serve(lane,reviewer,admission_gate,port,host='0.0.0.0'):
 class Handler(BaseHTTPRequestHandler):
  def log_message(self,*a):pass
  def output(self,b,m,code):self.send_response(code);self.send_header('Content-Type',m);self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer');self.end_headers();self.wfile.write(b)
  def res(self,data,code=200):self.output(json.dumps(data,ensure_ascii=False).encode(),'application/json; charset=utf-8',code)
  def gate(self):
      # Separate outer HTTP authorization for private staging. Reviewer token is sent only via a distinct header.
      have=self.headers.get('Authorization','');expect='Basic '+base64.b64encode(('staging:'+admission_gate).encode()).decode()
      if hmac.compare_digest(have,expect):return True
      self.send_response(401);self.send_header('WWW-Authenticate','Basic realm="Mahalla synthetic staging"');self.end_headers();return False
  def do_GET(self):
     if self.path=='/health':return self.res({'ok':True})
     if not self.gate():return
     if self.path.startswith('/fixture/'):
        v=lane.db.execute('SELECT body FROM stage_artifacts WHERE path=?',(self.path,)).fetchone()
        if not v:return self.res({},404)
        return self.output(v[0].encode(),'text/html; charset=utf-8' if self.path.endswith('.html') else 'application/json; charset=utf-8',200)
     if self.path not in ('/','/review','/consent'):return self.res({},404)
     self.output(page.encode(),'text/html; charset=utf-8',200)
  def do_POST(self):
     if not self.gate():return
     if self.headers.get('Origin')!='https://'+self.headers.get('Host',''):return self.res({'error':'origin'},403)
     try:
       n=int(self.headers.get('Content-Length',0));assert 0<n<8192
       b=json.loads(self.rfile.read(n));route=urlsplit(self.path).path
       if route=='/api/submit':return self.res({'id':lane.submit(b['admission'],b['cap'],b['fields'],b['declared'])})
       if route=='/api/applicant-preview':return self.res(lane.applicant_preview(b['id'],b['cap']))
       if route=='/api/consent':return self.res({'v':lane.consent(b['id'],b['cap'],b['version'],b['hash'],b['notice'],b['yes'])})
       if not hmac.compare_digest(self.headers.get('X-Staging-Reviewer',''),reviewer):return self.res({'error':'لا صلاحية'},403)
       if route=='/api/review-preview':
         _,v,p,*_=lane.read(b['id']);from independent_state import digest
         return self.res({'version':v,'public':p,'digest':digest(p)})
       if route=='/api/review-status':
        row=lane.read(b['id']); command=lane.state.read(row[4]) if row[4] else None
        return self.res({'phase':command[3] if command else 'review','tries':command[4] if command else 0,'path':('/fixture/'+row[4][:32]+'/index.html') if command and command[3]=='verified' else None,'search':('/fixture/'+row[4][:32]+'/search.html') if command and command[3]=='verified' else None})
       if route=='/api/edit':return self.res({'v':lane.change(b['id'],b['fields'],reviewer)})
       if route=='/api/approve':return self.res({'queued':bool(lane.approval(b['id'],reviewer,b['version'],b['hash']))})
       self.res({},404)
     except (Held,ValueError,KeyError,AssertionError,TypeError):self.res({'error':'النسخة غير صالحة أو تحتاج موافقة جديدة'},409)
 with HTTPServer((host,port),Handler) as server:server.serve_forever()
