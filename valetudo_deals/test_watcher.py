import json
import unittest
from pathlib import Path
import watcher as w
from daemon import load_options
CFG, _, _, _ = load_options({'price_overrides':[{'model':'Roborock S7','max_price':35,'exceptional_only':True}]})
HTML = """<div class="inzeraty"><div class="inzeratynadpis"><h2><a href="/inzerat/123/test.php">Dreame Z10 Pro</a></h2></div><div class="popis">Nefunkčný</div><div class="inzeratycena"><b>25 €</b></div><div class="inzeratylok">Bratislava<br>811 01</div></div>"""
def item(title,price,description=''):
    return {'id':'1','title':title,'price':price,'description':description,'location':'','url':'https://elektro.bazos.sk/inzerat/1/test.php'}
class Tests(unittest.TestCase):
    def test_models(self):
        self.assertEqual(len(CFG['models']),50)
        for text, expected in [('Dreame D9','Dreame D9'),('Dreame D9 Max',None),('Roborock S5 Max','Roborock S5 Max'),('Roborock S7 Pro Ultra','Roborock S7 Pro Ultra'),('Roborock S7 MaxV',None),('Mi Robot Vacuum Mop 2 Ultra','Xiaomi Vacuum-Mop 2 Ultra'),('Mi Robot Vacuum Mop 2 Pro',None),('Dreame L10s Ultra Gen 2',None),('Xiaomi X10+', 'Xiaomi X10 Plus')]:
            with self.subTest(text=text):
                model=w.find_model(text,CFG)
                self.assertEqual(model and model['name'],expected)
    def test_parser(self):
        x=w.parse_page(HTML)[0]
        self.assertEqual(x['title'],'Dreame Z10 Pro')
        self.assertEqual(x['location'],'Bratislava 811 01')
        self.assertEqual(w.classify(x,CFG)['model'],'Dreame Z10 Pro')
        with self.assertRaises(ValueError):
            w.parse_page('<html>blocked</html>')
    def test_filter(self):
        for title,price,expected in [('Roborock S7','35 €',True),('Roborock S7','36 €',False),('Roborock S7','Dohodou',False),('Dreame Z10 Pro','Dohodou',True),('Robotický vysávač','20 €',True),('Robotický vysávač Roborock S8','10 €',False),('Kefy pre Dreame Z10 Pro','10 €',False),('Dreame Z10 Pro','90 €',False),('Dreame Z10 Pro','80 €',True)]:
            with self.subTest(title=title,price=price):
                self.assertEqual(bool(w.classify(item(title,price),CFG)),expected)
        self.assertEqual(w.price_value('1 234,50 €'),1234.5)
        self.assertEqual(w.price_value('Zadarmo'),0)
    def test_price_drop(self):
        self.assertTrue(w.better({'numeric_price':5},{'numeric_price':10}))
        self.assertFalse(w.better({'numeric_price':10},{'numeric_price':10}))
        self.assertTrue(w.better({'numeric_price':10},{'numeric_price':None}))
if __name__=='__main__': unittest.main()
