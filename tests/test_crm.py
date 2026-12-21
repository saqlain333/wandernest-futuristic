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
    def test_pricing_validates_only_referenced_rates(self):
        from unittest.mock import patch
        rate = Rate(name='Transfer', region=BKK, basis='Unit', currency='INR',
                    rate='20', approved=True, start='2026-01-01', end='2026-12-31')
        job = trip(Line(rateId=rate.id), Line(rateId=rate.id, day=2), region=BKK)
        other = [Rate(name='Other service', region=BKK).model_dump() for _ in range(100)]
        expected = calculate(job, [rate.model_dump()], TODAY)
        with patch.object(Rate, 'model_validate', wraps=Rate.model_validate) as validate:
            result = calculate(job, other + [rate.model_dump()], TODAY)
            self.assertEqual(validate.call_count, 1)
        self.assertEqual(result, expected)
        self.assertFalse(calculate(job, other, TODAY)['ready'])

    def test_checkout_day(self):
        from crm_assistant import Proposal, align_moves
        stops=[dict(city='Pattaya',nights=2),dict(city='Bangkok',nights=2)]
        name='Intercity transfer Pattaya to Bangkok'
        proposal=Proposal(region='Thailand',adults=2,children=0,infants=0,stops=stops,
                          services=[dict(day=4,name=name)])
        align_moves(proposal,'2N Pattaya 2N Bangkok')
        self.assertEqual(proposal.services[0].day,3)
        job=trip(Line(day=4,name=name,category='Inter-hotel',basis='Unit',rate='1',currency='INR'),
                 region='Thailand',stops=stops,nights=4)
        self.assertFalse(calculate(job,[],TODAY)['ready'])
        job.lines[0].day=3
        self.assertTrue(calculate(job,[],TODAY)['ready'])

    def test_split_stay_and_return(self):
        stops=[dict(city='Bangkok',nights=2),dict(city='Phuket',nights=2),dict(city='Bangkok',nights=1)]
        line=Line(category='Hotel',basis='Room/night',city='Bangkok',occupancy='Double',
                  currency='INR',rate='90',name='Test',nights=5)
        job=trip(line,region='Thailand',stops=stops)
        self.assertFalse(calculate(job,[],TODAY)['ready'])
        line.nights=2
        job.lines=[line,line.model_copy(update={'city':'Phuket','day':3}),
                   line.model_copy(update={'day':5,'nights':1})]
        self.assertTrue(calculate(job,[],TODAY)['ready'])

    def test_ai_schema_rejects_prices(self):
        from crm_assistant import Proposal
        body=dict(region='Thailand',stops=[dict(city='Phuket',nights=2)],adults=2,
                  children=0,infants=0,services=[dict(day=1,name='Arrival')])
        self.assertEqual(Proposal.model_validate(body).services[0].day,1)
        body['services'][0]['price']=42
        with self.assertRaises(ValueError):
            Proposal.model_validate(body)

    def test_removed_rate_has_no_stale_cost(self):
        j=trip(Line(name='Old tour',rateId=uid(),rate='20',currency='INR'))
        result=calculate(j,[],TODAY)
        self.assertIsNone(result['selling'])
        self.assertFalse(result['ready'])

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
        self.assertTrue(res['ready'])
        r.approved=True
        r.start='2026-01-01'
        r.end='2026-05-01'
        self.assertTrue(calculate(j,[r.model_dump()],TODAY)['ready'])
        j.adults=9
        self.assertEqual(calculate(j,[r.model_dump()],TODAY)['subtotal'],'85.68')
        j.lines[0].day=2
        self.assertFalse(calculate(j,[r.model_dump()],TODAY)['ready'])

    def test_thailand_vehicle_combinations(self):
        rate=Rate(name='Airport ride',region=BKK,category='Airport',basis='Vehicle',currency='INR',
                  fleet=[dict(name='Car',capacity=3,rate='100'),dict(name='Innova',capacity=4,rate='140'),
                         dict(name='Van',capacity=10,rate='200')])
        pickup=Rate(name='Tour · private pickup and drop',region=BKK,category='Transfer',
                    basis='Unit',currency='INR',rate='50',note='Per pickup/drop. Verify capacity.')
        catalogue=[rate.model_dump(),pickup.model_dump()]
        # Full vans plus one tier appropriate to the remainder, not all vans.
        for pax,airport,pickups in [(1,100,50),(3,100,50),(4,140,50),(5,200,50),(10,200,50),
                                   (11,300,100),(13,300,100),(14,340,100),(15,400,100),
                                   (20,400,100),(21,500,150),(24,540,150),(25,600,150),(30,600,150)]:
            j=trip(Line(rateId=rate.id),Line(day=2,rateId=pickup.id),region='Thailand',adults=pax)
            res=calculate(j,catalogue,TODAY)
            self.assertTrue(res['ready'],(pax,res))
            self.assertEqual(res['rows'][0]['amount'],f'{airport:.2f}')
            self.assertEqual(res['rows'][1]['amount'],f'{pickups:.2f}')
        j=trip(Line(rateId=rate.id),Line(day=2,rateId=pickup.id),region='Thailand',adults=11)
        res=calculate(j,catalogue,TODAY)
        for row in res['rows']:
            self.assertIn('1 × Commuter Van',row['detail'])
            self.assertIn('1 × Sedan',row['detail'])
        j.lines[0].vehicle='Van'
        self.assertEqual(calculate(j,catalogue,TODAY)['rows'][0]['amount'],'400.00')
        j.lines[0].vehicle=''
        j.lines[0].qty=3
        self.assertEqual(calculate(j,catalogue,TODAY)['rows'][0]['amount'],'400.00')
        j.lines[1].capacity=3
        self.assertEqual(calculate(j,catalogue,TODAY)['rows'][1]['amount'],'200.00')

    def test_undated_rates_can_quote_without_approval(self):
        rate=Rate(region=BALI,name='Ticket',currency='INR',rate='25')
        job=trip(Line(rateId=rate.id))
        state=dict(jobs=[],rates=[rate.model_dump()])
        self.assertTrue(calculate(job,state['rates'],TODAY)['ready'])
        save_case(state,dict(job=job.model_dump(),status='Approved',confirmed=True),NOW)
        self.assertEqual(state['jobs'][0]['result']['selling'],'55.00')
        self.assertFalse(state['rates'][0]['approved'])
        self.assertEqual(state['rates'][0]['end'],'')
        rate.note='Conflicting duplicate. Verify price individually.'
        self.assertFalse(calculate(job,[rate.model_dump()],TODAY)['ready'])
        rate.note=''
        rate.end='2026-04-30'
        self.assertFalse(calculate(job,[rate.model_dump()],TODAY)['ready'])
        rate.end=''
        rate.rate=''
        self.assertFalse(calculate(job,[rate.model_dump()],TODAY)['ready'])

    def test_group_pickups_and_scope_checks(self):
        r=Rate(region=BKK,name='Show · private pickup and drop',category='Transfer',
               basis='Unit',currency='INR',rate='100',note='Per pickup/drop. Verify capacity.')
        j=trip(Line(rateId=r.id),region=HKT,adults=25)
        r.region=HKT
        self.assertFalse(calculate(j,[r.model_dump()],TODAY)['ready'])
        j.lines[0].capacity=10
        result=calculate(j,[r.model_dump()],TODAY)
        self.assertTrue(result['ready'])
        self.assertEqual(result['subtotal'],'300.00')
        j.airportMode='Private (PVT)'
        self.assertFalse(calculate(j,[r.model_dump()],TODAY)['ready'])
        j.airportMode=''
        j.scope='Include hotels'
        self.assertFalse(calculate(j,[r.model_dump()],TODAY)['ready'])
        j.scope=''
        j.tourMode='Not required'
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
