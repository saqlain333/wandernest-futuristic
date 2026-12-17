"""Run with python -m unittest discover -s tests -p test_crm.py. All prices synthetic."""
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from crm_pricing import Job, Line, Rate, calculate, uid
from crm_rates import BALI, BKK, HKT
from crm_store import pack, unpack
from crm import save_case, quote_payload, change_status, Problem

TODAY=date(2026,1,1)
NOW=datetime(2026,1,1,tzinfo=timezone.utc)


def trip(*lines,region=BALI,**kwargs):
    return Job(agent='Test',region=region,arrival='2026-05-01',base='INR',markup='10',lines=list(lines),**kwargs)


class Pricing(unittest.TestCase):
    def test_mixed_thailand_route(self):
        rates=[Rate(region=r,approved=True,name=name,basis='Unit',currency='INR',rate='100',
                    start='2026-01-01',end='2026-12-31').model_dump()
               for r,name in [(BKK,'Bangkok departure'),(HKT,'Phuket arrival')]]
        j=trip(*(Line(rateId=r['id'],day=3) for r in rates),
               Line(day=3,category='Flight',basis='Person',currency='INR',rate='50',name='Flight'),
               region='Thailand',stops=[dict(city='Bangkok',nights=2),dict(city='Phuket',nights=3)])
        state=dict(jobs=[],rates=rates)
        save_case(state,dict(job=j.model_dump(),status='Approved',confirmed=True),NOW)
        doc=quote_payload(state['jobs'][0])
        self.assertEqual(doc['route'],'Bangkok 2N → Phuket 3N')
        self.assertEqual(doc['total'],'330.00')
        self.assertEqual(len(doc['days']),3)
        j.region=BKK
        self.assertTrue(calculate(j,rates,TODAY)['ready'])
        j.region='Vietnam'
        self.assertFalse(calculate(j,rates,TODAY)['ready'])
        j.region='Thailand'
        j.nights=4
        self.assertFalse(calculate(j,rates,TODAY)['ready'])

    def test_disposal_applies_only_on_matching_day(self):
        vehicle=Line(day=2,category='Disposal',basis='Vehicle',name='Tour',currency='INR',capacity=3,rate='111')
        transfer=Line(day=2,category='Inter-hotel',basis='Unit',name='Hotel move',currency='INR',rate='13')
        j=trip(vehicle,transfer)
        self.assertEqual(calculate(j,[],TODAY)['subtotal'],'111.00')
        for region in [BKK,HKT]:
            self.assertEqual(calculate(trip(vehicle,transfer,region=region),[],TODAY)['subtotal'],'124.00')
        transfer.separate=True
        self.assertEqual(calculate(j,[],TODAY)['subtotal'],'124.00')
        transfer.separate=False
        transfer.day=3
        self.assertEqual(calculate(j,[],TODAY)['subtotal'],'124.00')
        transfer.rate=''
        self.assertFalse(calculate(j,[],TODAY)['ready'])

    def test_fleet_and_currency(self):
        r=Rate(name='Transfer',region=BKK,category='Airport',basis='Vehicle',currency='THB',
               fleet=[dict(name='Car',capacity=3,rate='11'),dict(name='Van',capacity=8,rate='17')])
        j=trip(Line(rateId=r.id),region=BKK,adults=4)
        self.assertIsNone(calculate(j,[r.model_dump()],TODAY)['selling'])
        j.fx={'THB':'2.52'}
        res=calculate(j,[r.model_dump()],TODAY)
        self.assertEqual(res['subtotal'],'42.84')
        self.assertFalse(res['ready'])
        r.approved=True
        r.start='2026-01-01'
        r.end='2026-05-01'
        self.assertTrue(calculate(j,[r.model_dump()],TODAY)['ready'])
        j.adults=9
        self.assertEqual(calculate(j,[r.model_dump()],TODAY)['subtotal'],'85.68')
        j.lines[0].day=2
        self.assertFalse(calculate(j,[r.model_dump()],TODAY)['ready'])

    def test_hotel_validity_room_nights_and_last_service(self):
        r=Rate(name='Stay',region=BALI,category='Hotel',basis='Room/night',currency='INR',
               rate='100.25',approved=True,start='2026-05-01',end='2026-05-02')
        j=trip(Line(rateId=r.id,nights=3,qty=2,occupancy='Twin'))
        res=calculate(j,[r.model_dump()],TODAY)
        self.assertEqual(res['subtotal'],'601.50')
        self.assertFalse(res['ready'])
        j.lines[0].nights=2
        self.assertTrue(calculate(j,[r.model_dump()],TODAY)['ready'])

    def test_child_policy_and_infant(self):
        r=Rate(name='Tickets',region=BALI,basis='Person',currency='INR',rate='20',child='4',
               approved=True,start='2026-02-01',end='2026-12-31')
        j=trip(Line(rateId=r.id),children=1,ages='7',infants=1)
        self.assertFalse(calculate(j,[r.model_dump()],TODAY)['ready'])
        r.infant='0'
        self.assertTrue(calculate(j,[r.model_dump()],TODAY)['ready'])
        j.adults=1
        self.assertFalse(calculate(j,[r.model_dump()],TODAY)['ready'])

    def test_quote_lock_and_guest_fields(self):
        state=dict(jobs=[],rates=[])
        job=trip(Line(category='Other',basis='Unit',currency='INR',rate='80',name='Example',
                      supplier='Internal provider'),notes='Internal note')
        body=dict(job=job.model_dump(),status='Approved',confirmed=True)
        save_case(state,body,NOW)
        self.assertRaises(Problem,save_case,state,body,NOW)
        doc=quote_payload(state['jobs'][0])
        self.assertNotIn('Internal',str(doc))
        self.assertEqual(doc['total'],'88.00')
        change_status(state,dict(id=job.id,status='Confirmed',paid='10'),NOW)
        self.assertRaises(Problem,change_status,state,dict(id=job.id,status='Confirmed',paid='100'),NOW)

    def test_tamper_detection(self):
        key=Fernet.generate_key()
        state={'jobs':[],'rates':[]}
        encrypted=pack(state,key)
        self.assertEqual(state,unpack(encrypted,key))
        self.assertRaises(InvalidToken,unpack,encrypted[1:],key)


if __name__=='__main__':
    unittest.main()
