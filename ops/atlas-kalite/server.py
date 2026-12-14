"""Independent WC quality feedback receiver. No patient database access."""
import os, sqlite3, json, hmac, time, uuid, html, threading, base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs
from pathlib import Path
DB=Path(os.environ.get("WC_DB","/data/wc.sqlite3"))
TOKEN=os.environ.get("WC_FEEDBACK_SECRET","")
ADMIN=os.environ.get("WC_ADMIN_PASSWORD","")
KEYS=("general","toilet","sink","smell","soap","paper")
LABELS=("Genel temizlik","Klozet","Lavabo","Koku","Sabun","Kağıt")
def db():
    c=sqlite3.connect(DB, timeout=10)
    c.execute("PRAGMA secure_delete=ON")
    c.execute("CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY, created INTEGER NOT NULL, ratings TEXT NOT NULL, urgent INTEGER NOT NULL, note TEXT NOT NULL, resolved INTEGER NOT NULL DEFAULT 0)")
    return c
def purge():
    with db() as c:
        c.execute("DELETE FROM feedback WHERE created < ?", (int(time.time())-90*86400,))
def validate(b):
    if not isinstance(b,dict) or set(b)!={"id","ratings","urgent","note"}: raise ValueError()
    if str(uuid.UUID(b["id"]))!=b["id"]: raise ValueError()
    r=b["ratings"]
    if not isinstance(r,dict) or set(r)!=set(KEYS) or any(type(v) is not int or not 0<=v<=5 for v in r.values()) or not any(r.values()): raise ValueError()
    if type(b["urgent"]) is not bool or not isinstance(b["note"],str) or len(b["note"])>400: raise ValueError()
    return b
def save(b):
    now=int(time.time())
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM feedback WHERE id=?",(b["id"],)).fetchone(): return True
        if c.execute("SELECT count(*) FROM feedback WHERE created>?",(now-60,)).fetchone()[0]>=20: return False
        c.execute("INSERT INTO feedback(id,created,ratings,urgent,note) VALUES(?,?,?,?,?)",(b["id"],now,json.dumps(b["ratings"]),int(b["urgent"]),b["note"]))
    return True
def authorized(actual,expected): return hmac.compare_digest(actual.encode(),expected.encode())
def dashboard():
    with db() as c:
        rows=c.execute("SELECT id,created,ratings,urgent,note,resolved FROM feedback ORDER BY created DESC").fetchall()
    averages=[]
    for k,l in zip(KEYS,LABELS):
        vs=[json.loads(row[2])[k] for row in rows if json.loads(row[2])[k]]
        averages.append(f"<li>{l}: {sum(vs)/len(vs):.1f}/5 ({len(vs)} yanıt)</li>" if vs else f"<li>{l}: —</li>")
    items=[]
    for id,created,ratings,urgent,note,resolved in rows[:200]:
        date=time.strftime("%d.%m.%Y %H:%M",time.gmtime(created))
        scores=" · ".join(f"{l}: {json.loads(ratings)[k] or '—'}" for k,l in zip(KEYS,LABELS))
        items.append(f"<article><b>{date} UTC · {'Çözüldü' if resolved else 'Açık'} {'· Öncelikli' if urgent else ''}</b><p>{scores}</p><p>{html.escape(note)}</p>"+("" if resolved else f'<form method="post" action="/resolve"><input type="hidden" name="id" value="{id}"><button>Çözüldü</button></form>')+"</article>")
    return '<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ATLAS Kalite</title><style>body{font:16px system-ui;max-width:850px;margin:30px auto;padding:0 20px;background:#f5f3ed;color:#233a2d}article{padding:16px;background:white;border:1px solid #ddd;border-radius:12px;margin:12px 0}button{padding:8px 14px}p{overflow-wrap:anywhere}</style><h1>ATLAS Kalite · WC</h1><p>Son 90 gün · '+str(len(rows))+' bildirim · '+str(sum(not r[5] and bool(r[3]) for r in rows))+' açık öncelikli bildirim</p><ul>'+''.join(averages)+'</ul><h2>Son 200 kayıt</h2>'+''.join(items)+'</html>'
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,body="",ctype="application/json",extra=None):
        self.send_response(status)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Type",ctype+"; charset=utf-8")
        if extra:
            for k,v in extra.items(): self.send_header(k,v)
        raw=body.encode(); self.send_header("Content-Length",str(len(raw))); self.end_headers();self.wfile.write(raw)
    def auth_admin(self):
        expected="Basic "+base64.b64encode(("admin:"+ADMIN).encode()).decode()
        if authorized(self.headers.get("Authorization",""),expected): return True
        self.reply(401,'{"ok":false}',extra={"WWW-Authenticate":'Basic realm="Atlas Kalite"'});return False
    def read(self,limit):
        n=int(self.headers.get("Content-Length","0"))
        if n<1 or n>limit: raise ValueError()
        return self.rfile.read(n)
    def do_GET(self):
        if self.server.server_port==8080 and self.path=="/health": return self.reply(200,'{"ok":true}')
        if self.server.server_port!=8081 or self.path!="/": return self.reply(404)
        if self.auth_admin(): self.reply(200,dashboard(),"text/html")
    def do_POST(self):
        try:
            if self.server.server_port==8080 and self.path=="/ingest":
                if not authorized(self.headers.get("Authorization",""),"Bearer "+TOKEN): return self.reply(401,'{"ok":false}')
                b=validate(json.loads(self.read(4096)))
                ok=save(b)
                return self.reply(200 if ok else 429,'{"ok":true}' if ok else '{"ok":false}')
            if self.server.server_port==8081 and self.path=="/resolve":
                if not self.auth_admin(): return
                origin=self.headers.get("Origin")
                if not origin or origin not in os.environ.get("WC_ADMIN_ORIGINS","http://localhost:8784,http://127.0.0.1:8784").split(","): return self.reply(403)
                id=parse_qs(self.read(200).decode())["id"][0];uuid.UUID(id)
                with db() as c:c.execute("UPDATE feedback SET resolved=1 WHERE id=?",(id,))
                return self.reply(303,extra={"Location":"/"})
            return self.reply(404)
        except (ValueError,TypeError,KeyError,UnicodeError): self.reply(400,'{"ok":false}')
        except Exception: self.reply(503,'{"ok":false}')
def serve():
    if len(TOKEN)<32 or len(ADMIN)<20: raise SystemExit("Configure independent strong secrets")
    DB.parent.mkdir(parents=True,exist_ok=True)
    purge()
    def cleaner():
        while True:
            time.sleep(3600)
            try:purge()
            except sqlite3.Error:pass
    threading.Thread(target=cleaner,daemon=True).start()
    admin=ThreadingHTTPServer(("0.0.0.0",8081),Handler)
    threading.Thread(target=admin.serve_forever,daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()
if __name__=="__main__":serve()
