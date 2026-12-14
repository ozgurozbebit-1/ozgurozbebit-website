import tempfile, unittest, uuid, time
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
    def test_purge(self):
        server.save(server.validate(self.payload(2)))
        with server.db() as c:
            c.execute("UPDATE feedback SET created=0")
            c.execute("UPDATE alerts SET created=0")
        server.purge()
        self.assertEqual(self.counts(),(0,0))
if __name__=="__main__":
    unittest.main()
