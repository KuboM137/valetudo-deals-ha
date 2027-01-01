import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import daemon
import watcher

class DaemonTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_state = watcher.STATE
        watcher.STATE = Path(self.temp.name) / "state.json"
    def tearDown(self):
        watcher.STATE = self.previous_state
        self.temp.cleanup()
    def test_generic_defaults_and_repeat_override(self):
        cfg,*_ = daemon.load_options({})
        self.assertEqual(len(cfg["models"]),50)
        self.assertFalse(any(m["exceptional_only"] for m in cfg["models"]))
        cfg,*_ = daemon.load_options({"price_overrides":[{"model":"Dreame L10 Pro","max_price":20,"exceptional_only":True}]})
        model=next(m for m in cfg["models"] if m["name"]=="Dreame L10 Pro")
        self.assertEqual(model["max_price"],20)
        self.assertTrue(model["exceptional_only"])
    def test_validation(self):
        for opts in ({"notify_action":"notify.x/../../config"}, {"scan_interval_minutes":1}, {"price_overrides":[{"model":"nonexistent","max_price":20}]}, {"recent_pages":3,"history_pages":2}):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                daemon.load_options(opts)
    def test_failed_notification_retries_then_acknowledges(self):
        cfg,*_ = daemon.load_options({"recent_pages":1,"history_pages":2})
        item= {"id":"42","title":"Dreame F9","description":"","price":"20 €","location":"Bratislava","url":"https://elektro.bazos.sk/inzerat/42/test.php"}
        with patch.object(watcher,"get_page",return_value=[item]), patch.object(watcher.time,"sleep"), patch.object(daemon,"notify",side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                daemon.cycle(cfg,"notify.signal_valetudo",False)
        st=watcher.read_state()
        self.assertEqual(len(st["pending"]),1)
        self.assertEqual(st["notified"],{})
        with patch.object(daemon,"notify") as send:
            daemon.cycle(cfg,"notify.signal_valetudo",False)
        send.assert_called_once()
        st=watcher.read_state()
        self.assertFalse(st["pending"])
        self.assertEqual(st["notified"]["42"]["numeric_price"],20)
    def test_dry_run_never_notifies(self):
        cfg,*_ = daemon.load_options({"recent_pages":1,"history_pages":2})
        item= {"id":"42","title":"Dreame F9","description":"","price":"20 €","location":"Bratislava","url":"https://elektro.bazos.sk/inzerat/42/test.php"}
        with patch.object(watcher,"get_page",return_value=[item]), patch.object(watcher.time,"sleep"), patch.object(daemon,"notify") as send:
            daemon.cycle(cfg,"notify.signal_valetudo",True)
        send.assert_not_called()
    def test_no_token(self):
        with patch.dict(os.environ,{},clear=True), self.assertRaises(RuntimeError):
            daemon.notify("notify.signal_valetudo","test")

if __name__=="__main__":
    unittest.main()
