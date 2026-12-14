import tempfile, unittest, uuid, time, threading, http.client, json
from http.server import ThreadingHTTPServer
from public_wc import make_handler
from pathlib import Path
import server
class AlertTests(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory()
        self.old=server.DB
        server.DB=Path(self.dir.name)/"wc.sqlite3"
    def tearDown(self):
        server.DB=self.old
        self.dir.cleanup()
    def payload(self, score=4, urgent=False):
        return {"id":str(uuid.uuid4()),"ratings":dict.fromkeys(server.KEYS,score),"urgent":urgent,"note":"sentetik not"}
    def counts(self):
        with server.db() as c:
            return c.execute("SELECT count(*) FROM feedback").fetchone()[0],c.execute("SELECT count(*) FROM alerts").fetchone()[0]
    def test_normal_and_missing(self):
        b=self.payload()
        b["ratings"]["paper"]=0
        self.assertTrue(server.save(server.validate(b)))
        self.assertEqual(self.counts(),(1,0))
    def test_low_and_duplicate(self):
        b=self.payload()
        b["ratings"]["sink"]=2
        self.assertTrue(server.save(server.validate(b)))
        self.assertTrue(server.save(server.validate(b)))
        self.assertEqual(self.counts(),(1,1))
    def test_urgent(self):
        self.assertTrue(server.save(server.validate(self.payload(5,True))))
        self.assertEqual(self.counts(),(1,1))
    def test_retry(self):
        server.save(server.validate(self.payload(2)))
        now=int(time.time())+1
        self.assertFalse(server.alert_once(lambda:False,now))
        self.assertFalse(server.alert_once(lambda:True,now+1))
        self.assertTrue(server.alert_once(lambda:True,now+61))
        self.assertFalse(server.alert_once(lambda:True,now+62))
        self.assertEqual(self.counts(),(1,1))
    def test_dashboard_priority_and_escaping(self):
        b=self.payload(2)
        b["note"]="<script>alert(1)</script>"
        server.save(server.validate(b))
        server.save(server.validate(self.payload(5)))
        page=server.dashboard(90,"open")
        self.assertIn("ATLAS KALİTE 2.0",page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;",page)
        self.assertNotIn("<script>alert(1)</script>",page)
        self.assertIn("Geri bildirimler · 1",page)
        self.assertIn("TSİ",page)
        with server.db() as c:
            c.execute("UPDATE feedback SET resolved=1 WHERE id=?",(b["id"],))
        self.assertIn("Geri bildirimler · 0",server.dashboard(90,"open"))
        self.assertIn("Geri bildirimler · 1",server.dashboard(90,"resolved"))
    def test_dashboard_empty_and_period(self):
        self.assertIn("Henüz değerlendirme yok.",server.dashboard(7))
        b=self.payload(4)
        server.save(server.validate(b))
        with server.db() as c:
            c.execute("UPDATE feedback SET created=? WHERE id=?",(int(time.time())-10*86400,b["id"]))
        self.assertEqual(len(server.period_rows(7)),0)
        self.assertEqual(len(server.period_rows(30)),1)
        self.assertEqual(server.date_tr(0),"01.01.1970 03:00")
    def test_csv_formula_escaping(self):
        b=self.payload()
        b["note"]="=1+1"
        server.save(server.validate(b))
        result=server.export_csv(90)
        self.assertTrue(result.startswith(chr(0xfeff)))
        self.assertIn("'=1+1",result)
    def test_purge(self):
        server.save(server.validate(self.payload(2)))
        with server.db() as c:
            c.execute("UPDATE feedback SET created=0")
            c.execute("UPDATE alerts SET created=0")
        server.purge()
        self.assertEqual(self.counts(),(0,0))
class PublicTests(unittest.TestCase):
    def setUp(self):
        self.dir=tempfile.TemporaryDirectory()
        root=Path(self.dir.name)
        (root/"wc.html").write_text("form")
        (root/"logo.png").write_bytes(b"logo")
        self.received=[]
        self.http=ThreadingHTTPServer(("127.0.0.1",0),make_handler(server.validate,lambda b:self.received.append(b) is None,"https://example.test",root))
        self.t=threading.Thread(target=self.http.serve_forever,daemon=True)
        self.t.start()
    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.t.join()
        self.dir.cleanup()
    def request(self,method,path,body=None,headers=None):
        c=http.client.HTTPConnection("127.0.0.1",self.http.server_port,timeout=4)
        try:
            c.request(method,path,body,headers or {})
            r=c.getresponse()
            return r.status,r.read()
        finally:c.close()
    def test_public_routes(self):
        self.assertEqual(self.request("GET","/geri-bildirim/wc/"),(200,b"form"))
        self.assertEqual(self.request("GET","/geri-bildirim/wc/logo.png"),(200,b"logo"))
        self.assertEqual(self.request("GET","/geri-bildirim/wc/?utm_source=chatgpt.com"),(200,b"form"))
        self.assertEqual(self.request("GET","/?utm_source=chatgpt.com"),(200,b"form"))
        self.assertEqual(self.request("GET","/logo.png?v=1"),(200,b"logo"))
        self.assertEqual(self.request("GET","/resolve?utm_source=chatgpt.com")[0],404)
        for path in ("/ingest","/resolve","/health","/geri-bildirim/wc/resolve","/geri-bildirim/wc/../"):
            self.assertEqual(self.request("GET",path)[0],404)
            self.assertEqual(self.request("POST",path)[0],404)
    def test_submission(self):
        b=json.dumps({"id":str(uuid.uuid4()),"ratings":dict.fromkeys(server.KEYS,4),"urgent":False,"note":""})
        headers={"Content-Type":"application/json","Origin":"https://example.test"}
        self.assertEqual(self.request("POST","/geri-bildirim/wc/submit",b,headers)[0],200)
        self.assertEqual(self.request("POST","/submit",b,{"Content-Type":"application/json"})[0],403)
        self.assertEqual(self.request("POST","/submit","bad",headers)[0],400)
        self.assertEqual(self.request("POST","/submit","x"*4097,headers)[0],413)
        self.assertEqual(len(self.received),1)
if __name__=="__main__":
    unittest.main()
