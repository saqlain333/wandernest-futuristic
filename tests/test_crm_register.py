import sys
from pathlib import Path
import unittest
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from voucher_book import record,summary


class Register(unittest.TestCase):
    def setUp(self):
        self.state={}
        self.req=dict(id='a'*32,version=0,company='Test Agency',booked='2026-12-01',
            pax=4,currency='INR',selling='100.50',sellUnit='Per person',purchasing='375.85',
            buyUnit='Total',fields=dict(guest='Guest',arrival='2027-01-01',departure='2027-01-04',
            destination='Thailand',reference='REF',pax='4'),hotels=[],messages={'':'Private'})
    def save(self,actor='Staff',admin=False,**extra):
        return record(self.state,{**self.req,**extra},actor,datetime(2026,12,5),admin)

    def test_edit_cancel(self):
        r=self.save()
        self.assertEqual(r['sale']-r['cost'],2615)
        self.assertNotIn('messages',summary(r))
        with self.assertRaises(ValueError):
            self.save(id='b'*32)
        with self.assertRaises(ValueError):
            self.save(version=1,actor='another')
        self.save(version=1,purchasing='450')
        self.assertEqual(len(self.state['voucherBook']),1)
        self.assertEqual(len(self.state['agents']),1)
        with self.assertRaises(ValueError):
            self.save(version=1)
        with self.assertRaises(ValueError):
            self.save(version=2,cancel=True)
        self.assertTrue(self.save(version=2,cancel=True,admin=True)['cancelled'])

    def test_travel_date_bounds(self):
        fields={**self.req['fields'],'arrival':'2026-12-28','departure':'2027-01-02'}
        for start,end in [('2026-12-27','2027-01-02'),('2026-12-28','2026-12-27'),
                          ('2026-12-28','2026-12-28'),('2026-12-28','2027-01-03')]:
            with self.assertRaises(ValueError):
                self.save(fields=fields,hotels=[['Test hotel',start,end,'','','Bangkok']])
        with self.assertRaises(ValueError):
            self.save(fields={**fields,'departure':'2026-12-27'})
        r=self.save(fields=fields,hotels=[['Test hotel','2026-12-28','2027-01-02','','','Bangkok']])
        self.assertEqual(r['departure'],'2027-01-02')

    def test_bad_amount(self):
        for v in ['-1','1.555','Infinity','','1e5']:
            with self.assertRaises(ValueError):
                self.save(selling=v)
        self.assertFalse(self.state['voucherBook'])
