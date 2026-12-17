import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from crm import change_status, update_work, voucher_payload, Problem


class Workflow(unittest.TestCase):
    def test_lifecycle(self):
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        job=dict(id='trip',reference='ABC',agent='Guest',region='Thailand',arrival='2026-03-01',
                 expires='',base='THB',adults=3,children=0,infants=0,terms='terms',nights=3,
                 lines=[{'supplier':'PRIVATE'}])
        e=dict(job=job,status='Sent',approvedOn='2026-01-01',history=[],
               result=dict(selling='300',subtotal='200',rows=[dict(day=1,name='Pickup',category='Airport')]))
        state={'jobs':[e]}
        follow=dict(action='followUp',id='trip',follow='2026-02-01',note='PRIVATE')
        update_work(state,follow,now)
        self.assertEqual(job['follow'],follow['follow'])
        pay=dict(status='Confirmed',id='trip',paid='300',supplierPaid='150')
        change_status(state,pay,now)
        self.assertEqual(len(e['operations']),1)
        with self.assertRaises(Problem):
            update_work(state,follow,now)
        with self.assertRaises(Problem):
            voucher_payload(e)
        ops=dict(action='operations',id='trip',operations=[dict(status='Confirmed',ref='PRIVATE')],actual='250')
        for invalid in [dict(actual='120'),dict(actual='NaN'),dict(operations=[])]:
            with self.assertRaises(Problem):
                update_work(state,{**ops,**invalid},now)
        update_work(state,ops,now)
        change_status(state,{**pay,'supplierPaid':'250'},now)
        voucher=voucher_payload(e)
        self.assertEqual(voucher['days'][0]['text'],'Pickup')
        self.assertNotIn('PRIVATE',str(voucher))
        self.assertNotIn('total',voucher)
        change_status(state,dict(status='Cancelled',id='trip'),now)
        with self.assertRaises(Problem):
            voucher_payload(e)
