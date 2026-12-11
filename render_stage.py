"""Private synthetic Render test server; disables all production inputs."""
import base64, binascii, os, re, time, threading
from urllib.parse import urlsplit

def high_entropy_format(value):
    # Render can generate base64-encoded 32-byte values; legacy local fixtures use hex.
    if re.fullmatch('[0-9a-f]{64}', value): return True
    if not re.fullmatch(r'[A-Za-z0-9+/_-]{43}=?', value): return False
    try: return len(base64.b64decode(value.rstrip('=')+'=', altchars=b'-_', validate=True)) == 32
    except (ValueError, binascii.Error): return False

if __name__=='__main__':
    if os.environ.get('MAHALLA_MODE')!='temporary-synthetic-only':raise RuntimeError('synthetic only')
    dsn=os.environ['STAGING_DATABASE_URL']; u=urlsplit(dsn)
    if u.path!='/mahalla_synthetic_only' or not (u.hostname or '').startswith('dpg-') or '.' in u.hostname:
        raise RuntimeError('expected isolated internal Render Postgres')
    access=os.environ['STAGING_GATE']; reviewer=os.environ['STAGING_REVIEWER']
    if not all(high_entropy_format(x) for x in (access,reviewer)) or access==reviewer:raise RuntimeError('distinct staging identities required')
    from pg_lane import PgLane
    import lane_demo_adapter
    port=int(os.environ['PORT']); lane=PgLane(dsn,reviewer)
    def loop():
        import urllib.request,base64
        from stage_publisher import Publisher
        w=PgLane(dsn,reviewer)
        def load(path):
            h={'Authorization':'Basic '+base64.b64encode(('staging:'+access).encode()).decode()}
            with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}'+path,headers=h),timeout=3) as response:
                return response.read(100_001).decode()
        worker=Publisher(w,load)
        while True:
            time.sleep(2)
            try:worker.run_once()
            except Exception:time.sleep(3)
    threading.Thread(target=loop,daemon=True).start()
    lane_demo_adapter.serve(lane,reviewer,access,port)
