"""Pricing fixtures are synthetic; the supplier sheet is never committed."""
import sys
import unittest
from pathlib import Path
from datetime import date
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from crm_rates import phuket_rates
from crm_pricing import Job, Line, calculate

class Phuket(unittest.TestCase):
    def test_vehicle_mix(self):
        rates=phuket_rates({15:['Phuket Airport - Patong Beach','','','120','150','']},'Test')['rates']
        for pax,total in [(1,120),(2,120),(3,150),(4,150),(8,150),(9,270),(10,270),(11,300),(16,300)]:
            job=Job(agent='Test',region='Thailand',arrival='2027-01-01',base='THB',markup='0',adults=pax,lines=[Line(rateId=rates[0]['id'])])
            result=calculate(job,rates,date(2026,1,1))
            self.assertEqual(float(result['rows'][0]['amount']),total)
        job.lines[0].vehicle='SUV'
        job.adults=2
        self.assertEqual(float(calculate(job,rates,date(2026,1,1))['rows'][0]['amount']),150)

    def test_separate_park_fee_and_three_columns(self):
        r=phuket_rates({99:['4 ISL Longtail with lunch','','100','80','','National Park 20/10'],
                        211:['6 Hours Disposal','','90','100','120','']},'Test')['rates']
        self.assertEqual([v['rate'] for v in r[-1]['fleet']],['100','120','120'])
        self.assertEqual(r[1]['slot'],'hkt-npf-99')
        self.assertEqual(r[1]['rate'],'20')
