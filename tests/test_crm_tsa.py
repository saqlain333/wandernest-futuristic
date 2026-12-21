"""Synthetic TSA layout tests; no confidential supplier tariffs."""
import sys,unittest
from pathlib import Path
from datetime import date
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from crm_rates import tsa_rates
from crm_pricing import Rate,Job,Line,calculate

def row(*values):
    return list(values)+['']*(14-len(values))

class TSA(unittest.TestCase):
    def test_distance_fleet_and_fee(self):
        src={'3.ROAD':{
          6:row('1','Hanoi','Airport - Hotel Pick up/ drop off','1h','50','Applicable for 4-7 seater car only'),
          7:row('2','Hanoi','Airport - Hotel Pick up/ drop off','2h','80','Applicable for all bus-size units'),
          189:row('ST','Vehicle size','Names','Price/km (1,000 VND)','Price/km (USD)','Remarks'),
          192:row('2','5 seat','Standard','6','0.2','2 pax max'),
          194:row('4','7 seat','Standard','7','0.3','3 pax max'),
          195:row('5','16 seats','Standard','8','0.4','12 pax max'),
          219:row('','','Price does not include a handling fee (mandatory operation fee + daily water)','2 USD per person per day'),
        },'5. SIGHTSEEING':{
          4:row('HANOI'),6:row('Temple','20','10','Free','25','0.8','0.4','Free'),
          7:row('Temple','20','10','Free','25','0.8','0.4','Free'),
          8:row('Closed attraction','20','10','Free','25','1','0.4','Free'),
          9:row('SIEM REAP'),10:row('Museum','30','20','Free','25','1.2','0.8','Free'),
        },'6.SIC TOURS':{
          9:row('1','Hanoi','Full-day city tour','1 day','8AM','Old Quarter','500','25','20','Daily'),
        }}
        rates,skipped=tsa_rates(src,'Synthetic')
        for r in rates: Rate.model_validate(r)
        airport=next(r for r in rates if r['slot']=='tsa-airport')
        fee=next(r for r in rates if r['slot']=='tsa-operations')
        self.assertEqual([v['rate'] for v in airport['fleet']],['10','15','32'])
        self.assertEqual(len([r for r in rates if r['name']=='Temple']),1)
        self.assertTrue(any(r['region']=='Cambodia' for r in rates))
        self.assertFalse(any('Closed' in r['name'] for r in rates))
        self.assertTrue(any(r['name'].startswith('SIC') for r in rates))
        j=Job(agent='Test',region='Vietnam',base='USD',arrival='2027-02-01',adults=4,nights=2,markup='0',
              lines=[Line(rateId=airport['id'])])
        self.assertFalse(calculate(j,rates,date(2026,12,21))['ready'])
        j.lines.append(Line(rateId=fee['id'],qty=3))
        result=calculate(j,rates,date(2026,12,21))
        self.assertTrue(result['ready'])
        self.assertEqual(result['subtotal'],'56.00')

if __name__=='__main__':unittest.main()
