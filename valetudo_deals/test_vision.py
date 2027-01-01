import json
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import daemon, vision, watcher

class VisionTests(unittest.TestCase):
    def setUp(self):
        self.cfg,*_=daemon.load_options({"price_overrides":[{"model":"Roborock S7","max_price":35,"exceptional_only":True}]})
        self.item={"id":"1234","title":"Roboticky vysavac","description":"","location":"","price":"65 €","url":"https://elektro.bazos.sk/inzerat/1234/robot.php"}
    def test_reference_manifest_covers_models(self):
        refs=json.loads(Path(vision.HERE/"references.json").read_text())
        self.assertEqual({r["model"] for r in refs},{m["name"] for m in self.cfg["models"]})
        self.assertTrue(all(vision.allowed(r["url"],vision.REFERENCE_HOSTS) for r in refs))
    def test_detail_image_filter(self):
        html='<a href="https://www.bazos.sk/img/1/234/1234.jpg"><img src="https://www.bazos.sk/img/1t/234/1234.jpg"></a><img src="https://www.bazos.sk/img/1/234/999.jpg"><img src="https://example.org/img/1/234/1234.jpg">'
        self.assertEqual(vision.listing_images(html,self.item["url"],"1234"),["https://www.bazos.sk/img/1/234/1234.jpg"])
        self.assertFalse(vision.allowed("https://valetudo.cloud@localhost/test.jpg",vision.REFERENCE_HOSTS))
    def test_rank_and_rejection(self):
        rows=[{"model":"A","vectors":[[1,0]]},{"model":"B","vectors":[[0,1]]}]
        ranking=vision.rank_vectors([[1,0]],rows)
        self.assertEqual(vision.choose(ranking,.78,.03),"A")
        self.assertIsNone(vision.choose([("A",.80),("B",.79)],.78,.03))
        self.assertIsNone(vision.choose([("A",.60),("B",.20)],.78,.03))
    def test_photo_price_override_and_unknown(self):
        result={"model":"Dreame L10s Ultra","method":"visual resemblance only","candidates":[("Dreame L10s Ultra",.88)]}
        d=vision.photo_deal(self.item,self.cfg,result,None)
        self.assertEqual(d["model"],"Possible match: Dreame L10s Ultra")
        self.assertIn("not probabilities",d["note"])
        result["model"]="Roborock S7"
        self.assertIsNone(vision.photo_deal(self.item,self.cfg,result,None))
        self.item["price"]="25 €"
        self.assertIn("Exceptional repeat candidate",vision.photo_deal(self.item,self.cfg,result,None)["model"])
    def test_known_not_overridden(self):
        self.item["title"]="Dreame L10s Ultra"
        base=watcher.classify(self.item,self.cfg)
        result={"model":"Roborock S7","method":"visual resemblance only","candidates":[]}
        d=vision.photo_deal(self.item,self.cfg,result,base)
        self.assertEqual(d["model"],"Dreame L10s Ultra")
        self.assertIn("Roborock S7",d["note"])
    def test_vision_in_scan(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            old=watcher.STATE
            try:
                watcher.STATE=Path(d)/"state.json"
                helper=Mock()
                helper.review.side_effect=lambda item,base:vision.photo_deal(item,self.cfg,{"model":"Dreame L10s Ultra","method":"visual","candidates":[]},base)
                with patch.object(watcher,"VISION",helper),patch.object(watcher,"get_page",return_value=[self.item]),patch.object(watcher.time,"sleep"):
                    batch=watcher.scan(watcher.read_state(),self.cfg)
                self.assertEqual(batch["count"],1)
                self.assertIn("Possible match",batch["message"])
            finally:
                watcher.STATE=old

if __name__=="__main__":
    unittest.main()
