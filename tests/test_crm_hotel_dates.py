"""Synthetic rates only; actual contracts stay in private storage."""
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from crm_rates import parse_rates
from crm_pricing import Job, Line, calculate
from crm import revise_rates, Problem

class HotelDates(unittest.TestCase):
    def test_contract_import_preserves_seasons(self):
        rows={n:['Thailand','Phuket','Demo Hotel Deluxe BB','Hotel','Room/night','THB',rate,'','','','FIT with breakfast',st,en,'demo contract.pdf','','','7','Worldwide']
              for n,(st,en,rate) in enumerate([('2027-01-01','2027-01-10','100'),('2027-01-11','2027-03-31','100')],2)}
        with patch('crm_rates.read_workbook',return_value={'RATES':rows}):
            parsed=parse_rates(b'','Synthetic')
        self.assertEqual(len(parsed['rates']),2)
        state={'rates':[]};now=datetime(2026,12,22,tzinfo=timezone.utc)
        revise_rates(state,{'action':'importRates','rates':parsed['rates']},now)
        revise_rates(state,{'action':'importRates','rates':parsed['rates']},now)
        self.assertEqual(len(state['rates']),2)
        self.assertEqual({r['start'] for r in state['rates']},{'2027-01-01','2027-01-11'})
        r=next(r for r in state['rates'] if r['start']=='2027-01-01')
        j=Job(region='Thailand',agent='Test',base='THB',arrival='2027-01-09',nights=3,adults=2,markup='0',lines=[Line(rateId=r['id'],nights=3,occupancy='Double')])
        self.assertIsNone(calculate(j,state['rates'],now.date())['rows'][0]['amount'])
        j.lines[0].nights=2
        self.assertEqual(calculate(j,state['rates'],now.date())['rows'][0]['amount'],'200.00')
        j.channel='B2C'
        self.assertIsNone(calculate(j,state['rates'],now.date())['rows'][0]['amount'])
        with self.assertRaises(Problem):
            revise_rates(state,{'action':'approveRates','ids':[r['id']],'currency':'THB','start':'2027-01-01','end':'2027-12-31','confirmed':True},now)
if __name__=='__main__': unittest.main()
