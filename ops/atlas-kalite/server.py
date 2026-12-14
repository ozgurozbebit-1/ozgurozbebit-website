"""Independent WC quality feedback receiver. No patient database access."""
import os, sqlite3, json, hmac, time, uuid, html, threading, base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
import re, csv, io
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
from pathlib import Path
DB=Path(os.environ.get("WC_DB","/data/wc.sqlite3"))
TOKEN=os.environ.get("WC_FEEDBACK_SECRET","")
ADMIN=os.environ.get("WC_ADMIN_PASSWORD","")
BOT_TOKEN=os.environ.get("WC_TELEGRAM_BOT_TOKEN","")
CHAT_ID=os.environ.get("WC_TELEGRAM_CHAT_ID","")
ALERT_TEXT="ATLAS Kalite: Yeni öncelikli WC geri bildirimi var. Ayrıntıları özel yönetim panelinden kontrol ediniz."
KEYS=("general","toilet","sink","smell","soap","paper")
LABELS=("Genel temizlik","Klozet","Lavabo","Koku","Sabun","Kağıt")
def db():
    c=sqlite3.connect(DB, timeout=10)
    c.execute("PRAGMA secure_delete=ON")
    c.execute("CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY, created INTEGER NOT NULL, ratings TEXT NOT NULL, urgent INTEGER NOT NULL, note TEXT NOT NULL, resolved INTEGER NOT NULL DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS alerts(id TEXT PRIMARY KEY, created INTEGER NOT NULL, next_try INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, sent INTEGER NOT NULL DEFAULT 0)")
    return c
def purge():
    with db() as c:
        cutoff=int(time.time())-90*86400
        c.execute("DELETE FROM feedback WHERE created < ?", (cutoff,))
        c.execute("DELETE FROM alerts WHERE created < ?", (cutoff,))
def validate(b):
    if not isinstance(b,dict) or set(b)!={"id","ratings","urgent","note"}: raise ValueError()
    if str(uuid.UUID(b["id"]))!=b["id"]: raise ValueError()
    r=b["ratings"]
    if not isinstance(r,dict) or set(r)!=set(KEYS) or any(type(v) is not int or not 0<=v<=5 for v in r.values()) or not any(r.values()): raise ValueError()
    if type(b["urgent"]) is not bool or not isinstance(b["note"],str) or len(b["note"])>400: raise ValueError()
    return b
def needs_alert(b):
    scores=[v for v in b["ratings"].values() if v>0]
    return b["urgent"] or any(v<=2 for v in scores)
def save(b):
    now=int(time.time())
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM feedback WHERE id=?",(b["id"],)).fetchone(): return True
        if c.execute("SELECT count(*) FROM feedback WHERE created>?",(now-60,)).fetchone()[0]>=20: return False
        c.execute("INSERT INTO feedback(id,created,ratings,urgent,note) VALUES(?,?,?,?,?)",(b["id"],now,json.dumps(b["ratings"]),int(b["urgent"]),b["note"]))
        if needs_alert(b):
            c.execute("INSERT INTO alerts(id,created,next_try) VALUES(?,?,?)",(b["id"],now,now))
    return True
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None
def send_telegram():
    data=json.dumps({"chat_id":CHAT_ID,"text":ALERT_TEXT,"link_preview_options":{"is_disabled":True}}).encode()
    req=Request("https://api.telegram.org/bot"+BOT_TOKEN+"/sendMessage",data=data,headers={"Content-Type":"application/json"},method="POST")
    with build_opener(NoRedirect()).open(req,timeout=8) as r:
        return json.loads(r.read(16384)).get("ok") is True
def alert_once(sender=send_telegram,now=None):
    now=int(time.time()) if now is None else now
    with db() as c:
        row=c.execute("SELECT id,attempts FROM alerts WHERE sent=0 AND next_try<=? AND created>=? ORDER BY created LIMIT 1",(now,now-86400)).fetchone()
    if not row:return False
    try:ok=sender() is True
    except Exception:ok=False
    with db() as c:
        if ok:c.execute("UPDATE alerts SET sent=1 WHERE id=?",(row[0],))
        else:c.execute("UPDATE alerts SET attempts=attempts+1,next_try=? WHERE id=?",(now+min(3600,60*2**min(row[1],6)),row[0]))
    return ok
def alert_worker():
    while True:
        try:alert_once()
        except Exception:pass
        time.sleep(30)
def authorized(actual,expected): return hmac.compare_digest(actual.encode(),expected.encode())
TR=timezone(timedelta(hours=3))
def period_rows(days=90):
    days=days if days in (1,7,30,90) else 90
    now=datetime.now(TR)
    start=int((now.replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(days=days-1)).timestamp()) if days<90 else int(time.time())-90*86400
    with db() as c:
        return c.execute("SELECT id,created,ratings,urgent,note,resolved FROM feedback WHERE created>=? ORDER BY created DESC",(start,)).fetchall()
def priority(row):
    return needs_alert({"ratings":json.loads(row[2]),"urgent":bool(row[3])})
def date_tr(ts):
    return datetime.fromtimestamp(ts,TR).strftime("%d.%m.%Y %H:%M")
def mean(values):
    return sum(values)/len(values) if values else None
def fmt(v):
    return "—" if v is None else f"{v:.1f}/5"
def rating_color(v):
    return "bad" if v is not None and v<=2 else "mid" if v is not None and v<4 else "good"
def dashboard(days=90, view="all"):
    rows=period_rows(days)
    data=[json.loads(r[2]) for r in rows]
    score=mean([v for d in data for v in d.values() if v])
    open_count=sum(priority(r) and not r[5] for r in rows)
    resolved=sum(bool(r[5]) for r in rows)
    bars=[]
    for k,l in zip(KEYS,LABELS):
        vs=[d[k] for d in data if d[k]]
        avg=mean(vs)
        bars.append(f'<div class="metric"><div><b>{l}</b><span>{fmt(avg)} · {len(vs)} yanıt</span></div><div class="track"><i class="{rating_color(avg)}" style="width:{(avg or 0)*20:.1f}%"></i></div></div>')
    trend={}
    for r,d in zip(rows,data):
        key=datetime.fromtimestamp(r[1],TR).strftime("%Y-%m-%d")
        trend.setdefault(key,[]).extend(v for v in d.values() if v)
    points=[]
    for day,values in sorted(trend.items())[-30:]:
        avg=mean(values)
        points.append(f'<div class="day"><b>{fmt(avg)}</b><div class="column"><i class="{rating_color(avg)}" style="height:{(avg or 0)*20:.1f}%"></i></div><small>{day[8:10]}.{day[5:7]}</small></div>')
    items=[]
    filtered=[r for r in rows if view=="all" or (view=="open" and priority(r) and not r[5]) or (view=="resolved" and r[5]) or (view=="normal" and not priority(r) and not r[5])]
    for r in filtered[:200]:
        rid,created,ratings,urgent,note,done=r
        flagged=priority(r)
        status="Çözüldü" if done else "Öncelikli" if flagged else "Normal"
        cls="good" if done else "bad" if flagged else "neutral"
        scores="".join(f'<span class="score {rating_color(v) if v else "neutral"}">{l} <b>{v or "—"}</b></span>' for l,v in zip(LABELS,(json.loads(ratings)[k] for k in KEYS)))
        action="" if done else f'<form method="post" action="/resolve"><input type="hidden" name="id" value="{rid}"><button>Çözüldü olarak işaretle</button></form>' if flagged else ""
        # Test deletion requires explicit typed confirmation for the chosen record.
        action+=f'<details class="testdelete"><summary>Test kaydı işlemi</summary><form method="post" action="/delete-test"><input type="hidden" name="id" value="{rid}"><label>Yalnızca kendi deneme kaydınız ise TEST yazın <input name="confirm" required pattern="TEST" size="6" autocomplete="off"></label><button class="danger">Test kaydını sil</button></form></details>'
        items.append(f'<article><div class="recordhead"><b>{date_tr(created)} · TSİ</b><span class="tag {cls}">{status}</span></div><div class="scores">{scores}</div>'+ (f'<p class="note">{html.escape(note)}</p>' if note else "")+f'<div class="actions">{action}</div></article>')
    def link(d,v,label,active):
        return f'<a class="pill {"active" if active else ""}" href="/?days={d}&amp;view={v}">{label}</a>'
    periods="".join(link(d,view,l,days==d) for d,l in [(1,"Bugün"),(7,"7 gün"),(30,"30 gün"),(90,"90 gün")])
    filters="".join(link(days,v,l,view==v) for v,l in [("all","Tümü"),("open","Açık öncelikli"),("resolved","Çözülen"),("normal","Normal")])
    cards="".join(f'<div class="kpi"><small>{l}</small><strong>{v}</strong></div>' for l,v in [("Değerlendirme",len(rows)),("Ortalama puan",fmt(score)),("Açık öncelikli",open_count),("Çözülen",resolved)])
    return """<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ATLAS Kalite 2.0</title><style>
*{box-sizing:border-box}body{margin:0;background:#f3f5f1;color:#233b30;font:15px/1.5 system-ui,sans-serif}main{max-width:1120px;margin:auto;padding:24px}header{display:flex;align-items:center;gap:16px;background:#203e31;color:#fff;padding:22px;border-radius:20px}header img{width:68px;height:68px;object-fit:contain;background:white;border-radius:50%}h1,h2,p{margin:0}h1{font-size:27px;letter-spacing:-.5px}header p{color:#d5e3d9}h2{font-size:19px;margin-bottom:14px}small{color:#617166}header small{color:#c7dbce}.toolbar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:20px 0}.pill,button{border:1px solid #d1d9d1;background:white;color:#254333;border-radius:9px;padding:9px 13px;font:inherit;text-decoration:none;cursor:pointer}.active,button:hover{background:#315f48;color:white;border-color:#315f48}.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.kpi,.panel,article{background:white;border:1px solid #dbe2d9;border-radius:15px;padding:18px}.kpi strong{display:block;font-size:32px;margin-top:6px;letter-spacing:-1px}.charts{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:16px 0}.metric{margin:11px 0}.metric>div:first-child,.recordhead{display:flex;align-items:center;justify-content:space-between;gap:8px}.metric span{font-size:12px;color:#5d7063}.track{height:9px;background:#e9eee8;border-radius:9px;overflow:hidden;margin-top:5px}.track i{display:block;height:100%;border-radius:9px}.good{background:#347b56;color:white}.mid{background:#e2b458;color:#382c16}.bad{background:#a53f3f;color:white}.neutral{background:#e7ede7;color:#314c3a}.trend{display:flex;gap:7px;overflow-x:auto;align-items:flex-end;min-height:168px;padding-bottom:7px}.day{min-width:44px;flex:1;text-align:center;font-size:11px}.column{height:110px;display:flex;align-items:flex-end;background:#f0f3ed;border-radius:5px;overflow:hidden}.column i{display:block;width:100%;border-radius:5px 5px 0 0}.tag,.score{display:inline-block;padding:5px 9px;border-radius:8px;font-size:12px}.scores{display:flex;gap:6px;flex-wrap:wrap;margin:12px 0}.note{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f5ef;padding:11px;border-radius:8px}.actions{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-top:12px}.actions form{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.testdelete{font-size:12px;color:#67776b}.testdelete input{padding:5px;border:1px solid #bbb;border-radius:5px}.danger{color:#a53f3f}article{margin-bottom:10px}.right{margin-left:auto}.foot{margin-top:20px;color:#657469;font-size:12px}@media(max-width:700px){main{padding:12px}.kpis{grid-template-columns:1fr 1fr}.charts{grid-template-columns:1fr}.kpi strong{font-size:26px}.right{margin-left:0}header{padding:15px}h1{font-size:21px}}@media print{body{background:white}main{padding:0}.toolbar,.actions,.foot{display:none!important}header,.good,.bad,.mid,.neutral{-webkit-print-color-adjust:exact;print-color-adjust:exact}.panel,article,.kpi{break-inside:avoid}.charts{grid-template-columns:1fr 1fr}}
</style><main><header><img src="/logo.png" alt=""><div><small>ÖZGÜR ÖZBEBİT · PSİKİYATRİ UZMANI</small><h1>ATLAS KALİTE 2.0</h1><p>Tuvalet ve hijyen · Özel yönetim paneli</p></div></header>"""+f'<div class="toolbar">{periods}<a class="pill right" href="/export.csv?days={days}">Excel (CSV)</a><a class="pill" href="/?days={days}&amp;view={view}&amp;print=1">Yazdır / PDF (Ctrl/Cmd+P)</a></div><section class="kpis">{cards}</section><section class="charts"><div class="panel"><h2>Hijyen performansı</h2>{"".join(bars)}</div><div class="panel"><h2>Günlük ortalama</h2><div class="trend">{"".join(points) or "Henüz değerlendirme yok."}</div><small>Son 30 değerlendirme günü · 1–5 puan</small></div></section><h2>Geri bildirimler · {len(filtered)}</h2><div class="toolbar">{filters}</div>{"".join(items) or "<p>Bu aralıkta kayıt yok.</p>"}<p class="foot">En fazla 200 kayıt gösterilir. 90 günlük saklama · Türkiye saati · Puan 0 değerlendirme dışıdır.</p></main></html>'
def export_csv(days):
    def safe(v):
        # Prevent spreadsheet formula injection from optional notes.
        return "'"+v if v.lstrip().startswith(("=","+","-","@")) or v.startswith(("\\t","\\r","\\n")) else v
    out=io.StringIO()
    w=csv.writer(out,delimiter=";")
    w.writerow(["Tarih (TSİ)",*LABELS,"Öncelikli","Çözüldü","Not"])
    for r in period_rows(days):
        d=json.loads(r[2])
        w.writerow([date_tr(r[1]),*(d[k] or "" for k in KEYS),"Evet" if priority(r) else "Hayır","Evet" if r[5] else "Hayır",safe(r[4])])
    return "\ufeff"+out.getvalue()
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,body="",ctype="application/json",extra=None):
        self.send_response(status)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Type",ctype+"; charset=utf-8")
        if extra:
            for k,v in extra.items(): self.send_header(k,v)
        raw=body if isinstance(body,bytes) else body.encode(); self.send_header("Content-Length",str(len(raw))); self.end_headers();self.wfile.write(raw)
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
        path=urlsplit(self.path)
        if self.server.server_port!=8081 or path.path not in ("/","/logo.png","/export.csv"): return self.reply(404)
        if not self.auth_admin():return
        q=parse_qs(path.query)
        days=int(q.get("days",["90"])[0]) if q.get("days",["90"])[0] in ("1","7","30","90") else 90
        view=q.get("view",["all"])[0]
        if view not in ("all","open","resolved","normal"):view="all"
        if path.path=="/logo.png":return self.reply(200,Path("/app/logo.png").read_bytes(),"image/png")
        if path.path=="/export.csv":return self.reply(200,export_csv(days),"text/csv",{"Content-Disposition":'attachment; filename="atlas-kalite.csv"'})
        self.reply(200,dashboard(days,view),"text/html")
    def do_POST(self):
        try:
            if self.server.server_port==8080 and self.path=="/ingest":
                if not authorized(self.headers.get("Authorization",""),"Bearer "+TOKEN): return self.reply(401,'{"ok":false}')
                b=validate(json.loads(self.read(4096)))
                ok=save(b)
                return self.reply(200 if ok else 429,'{"ok":true}' if ok else '{"ok":false}')
            if self.server.server_port==8081 and self.path in ("/resolve","/delete-test"):
                if not self.auth_admin(): return
                origin=self.headers.get("Origin")
                if not origin or origin not in os.environ.get("WC_ADMIN_ORIGINS","http://localhost:8784,http://127.0.0.1:8784").split(","): return self.reply(403)
                fields=parse_qs(self.read(300).decode())
                id=fields["id"][0];uuid.UUID(id)
                with db() as c:
                    if self.path=="/delete-test":
                        if fields.get("confirm")!=["TEST"]:return self.reply(400)
                        c.execute("DELETE FROM alerts WHERE id=?",(id,))
                        c.execute("DELETE FROM feedback WHERE id=?",(id,))
                    else:c.execute("UPDATE feedback SET resolved=1 WHERE id=?",(id,))
                return self.reply(303,extra={"Location":"/"})
            return self.reply(404)
        except (ValueError,TypeError,KeyError,UnicodeError): self.reply(400,'{"ok":false}')
        except Exception: self.reply(503,'{"ok":false}')
def serve():
    if len(TOKEN)<32 or len(ADMIN)<20: raise SystemExit("Configure independent strong secrets")
    if bool(BOT_TOKEN)!=bool(CHAT_ID): raise SystemExit("Configure both Telegram variables or neither")
    if BOT_TOKEN and (not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{20,}",BOT_TOKEN) or not re.fullmatch(r"[1-9][0-9]*",CHAT_ID)): raise SystemExit("Use a dedicated bot and private chat ID")
    DB.parent.mkdir(parents=True,exist_ok=True)
    purge()
    def cleaner():
        while True:
            time.sleep(3600)
            try:purge()
            except sqlite3.Error:pass
    threading.Thread(target=cleaner,daemon=True).start()
    if BOT_TOKEN: threading.Thread(target=alert_worker,daemon=True).start()
    public_origin=os.environ.get("WC_PUBLIC_ORIGIN","")
    if public_origin:
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?",public_origin): raise SystemExit("Configure HTTPS public origin")
        from public_wc import make_handler
        public=ThreadingHTTPServer(("0.0.0.0",8082),make_handler(validate,save,public_origin))
        threading.Thread(target=public.serve_forever,daemon=True).start()
    admin=ThreadingHTTPServer(("0.0.0.0",8081),Handler)
    threading.Thread(target=admin.serve_forever,daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()
if __name__=="__main__":serve()
