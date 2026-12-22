import unittest
from datetime import date
from copy import deepcopy
from decimal import Decimal
from crm_managers import report,page_html

class ManagerTests(unittest.TestCase):
    def test_reports_are_read_only_and_separate(self):
        state={'jobs':[{'job':{'reference':'R1','base':'USD','agent':'<script>','tax':'10','arrival':'2026-12-25'},'status':'Confirmed','history':[['Confirmed','2026-12-01']], 'result':{'selling':'100','rows':[{'name':'Hotel'}]},'paid':'50','actual':'70','supplierPaid':'20','operations':[{'status':'Requested'}]}], 'rates':[{'supplier':'S','approved':False}], 'voucherBook':[{'booked':'2026-12-02','company':'A','currency':'USD','sale':20000,'cost':10000}]}
        before=deepcopy(state)
        r=report(state,date(2026,12,23))
        self.assertEqual(state,before)
        self.assertEqual(r['totals'][('<script>','USD')],[1,Decimal(100),Decimal(20)])
        self.assertEqual(r['voucher_totals'][('A','USD')],[1,Decimal(200),Decimal(100)])
        self.assertEqual(len(r['pending']),1)
        self.assertEqual(len(r['rates']),1)
        self.assertEqual(len(r['balances']),2)
        self.assertNotIn('<script>',page_html(r,'ledger'))
    def test_missing_values_not_invented(self):
        r=report({'jobs':[{'status':'Confirmed','job':{'reference':'X'},'history':[['Confirmed','2026-12-03']],'result':{'selling':10}}]},date(2026,12,23))
        self.assertEqual(len(r['totals']),0)
        self.assertEqual(len(r['balances']),0)
        self.assertTrue(r['gaps'])
    def test_empty(self):
        self.assertIn('No matching recorded items',page_html(report({},date(2026,12,23)),'orion'))
if __name__=='__main__':
    unittest.main()
