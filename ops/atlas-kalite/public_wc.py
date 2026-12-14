"""Public WC-only HTTP handler; no administrative or bearer-auth routes."""
import json
from pathlib import Path
from http.server import BaseHTTPRequestHandler

PREFIX="/geri-bildirim/wc"
ROOT=Path("/app")

def make_handler(validate, save, origin, root=ROOT):
    class PublicWC(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def setup(self):
            super().setup()
            self.connection.settimeout(10)
        def reply(self,code,data=b"",ctype="text/plain; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type",ctype)
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Robots-Tag","noindex, nofollow")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            # Funnel versions may preserve or strip the selected mount prefix.
            path=self.path.partition("?")[0]
            if path in (PREFIX,PREFIX+"/","/"):
                return self.reply(200,(root/"wc.html").read_bytes(),"text/html; charset=utf-8")
            if path in (PREFIX+"/logo.png","/logo.png"):
                return self.reply(200,(root/"logo.png").read_bytes(),"image/png")
            return self.reply(404)
        def do_POST(self):
            if self.path not in (PREFIX+"/submit","/submit"):
                return self.reply(404)
            if self.headers.get("Origin")!=origin:
                return self.reply(403)
            if self.headers.get("Content-Type","").split(";")[0].strip().lower()!="application/json" or self.headers.get("Transfer-Encoding"):
                return self.reply(415)
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 1<=n<=4096:
                    return self.reply(413)
                b=validate(json.loads(self.rfile.read(n)))
                ok=save(b)
                return self.reply(200 if ok else 429,b'{"ok":true}' if ok else b'{"ok":false}',"application/json")
            except (ValueError,TypeError,KeyError,UnicodeError):
                return self.reply(400,b'{"ok":false}',"application/json")
            except Exception:
                return self.reply(503,b'{"ok":false}',"application/json")
    return PublicWC
