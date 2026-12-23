import sys, unittest
from pathlib import Path
from datetime import date
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from crm_pricing import Job, Rate, Line, calculate

class TigerFamily(unittest.TestCase):
    def test_family_tickets(self):
        smallest=Rate(id='a'*24,region='Phuket & Krabi',name='Smallest Tiger',slot='hkt-277',basis='Person',rate='100',child='80')
        medium=Rate(id='b'*24,region='Phuket & Krabi',name='Medium Tiger',slot='hkt-273',basis='Person',rate='200',child='150')
        catalogue=[smallest.model_dump(),medium.model_dump()]
        job=Job(region='Thailand',base='THB',arrival='2027-01-02',agent='Test',markup='0',adults=2,children=1,ages='16')
        def price(rate,label='',age='16'):
            job.ages=age
            job.lines=[Line(rateId=rate.id,label=label)]
            return calculate(job,catalogue,date(2026,12,24))
        r=price(smallest,'Tiger Park · Smallest Tiger ticket')
        self.assertTrue(r['ready'],r)
        self.assertEqual(r['subtotal'],'280.00')
        self.assertFalse(price(medium)['ready'])
        self.assertFalse(price(smallest,'Tiger Park Medium Tiger')['ready'])
        self.assertTrue(price(medium,age='17')['ready'])
        job.ages='16'
        job.lines=[Line(name='Tiger Cave Temple',rate='100',child='80')]
        self.assertTrue(calculate(job,catalogue,date(2026,12,24))['ready'])
