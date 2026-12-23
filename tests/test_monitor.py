import json
import unittest
from monitor import eligible_coach, parse_config, new_matches, notify_text

class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.watch=parse_config(json.dumps({"origins":["สถานี A","สถานี B"],"destination":"สถานี C","date":"2026-12-26","passengers":2,"classes":[1,2]}))
    def test_class_filter(self):
        self.assertTrue(eligible_coach("รถนอน ชั้น 2 - ผู้โดยสารทั่วไป",True,(1,2)))
        self.assertTrue(eligible_coach("รถนอน ชั้น 1",True,(1,2)))
        self.assertFalse(eligible_coach("รถนอน ชั้น 2 - ผู้โดยสารทั่วไป",False,(1,2)))
        self.assertFalse(eligible_coach("รถนั่ง ชั้น 3",True,(1,2)))
        self.assertFalse(eligible_coach("รถนอน ชั้น 2 - ผู้พิการ",True,(1,2)))
        self.assertFalse(eligible_coach("รถนอน ชั้น 2 - สตรีและเด็ก",True,(1,2)))
        self.assertFalse(eligible_coach("รูปแบบไม่รู้จัก",True,(1,2)))
    def test_dedup(self):
        r=[{"id":"a"},{"id":"b"}]
        self.assertEqual(new_matches(r,["a"]),[{"id":"b"}])
        self.assertEqual(new_matches(r,["a","b"]),[])
    def test_config(self):
        self.assertEqual(self.watch.passengers,2)
        self.assertEqual(self.watch.classes,(1,2))
        with self.assertRaises(ValueError):
            parse_config('{"origins":["A"],"destination":"B","date":"2026-12-26","passengers":0}')
    def test_alert(self):
        msg=notify_text(self.watch,"สถานี A",[{"id":"a","train":"23","dep":"01:00","arr":"05:00","title":"รถนอน ชั้น 2"}])
        self.assertIn("2 คน",msg)
        self.assertIn("ไม่ได้ยืนยัน",msg)
        self.assertIn("https://dticket.railway.co.th",msg)
if __name__=="__main__":
    unittest.main()
