"""ORION/LEDGER route QA: genuine signed sessions, synthetic storage only."""
import os
import unittest
from copy import deepcopy
from fastapi import FastAPI
from fastapi.responses import Response
from fastapi.testclient import TestClient
import crm
import studio_security as guard

class ManagerRouteTests(unittest.TestCase):
    def setUp(self):
        self.env={k:os.environ.get(k) for k in ('VOUCHER_ADMIN_PASSWORD','VOUCHER_STUDIO_PASSWORD','AUTH_GITHUB_TOKEN','CRM_DATA_KEY')}
        os.environ.update(VOUCHER_ADMIN_PASSWORD='test-admin-only',VOUCHER_STUDIO_PASSWORD='test-staff-only',AUTH_GITHUB_TOKEN='test-managed-only',CRM_DATA_KEY='fixture-key-only')
        self.state={'jobs':[],'rates':[{'supplier':'<supplier>','name':'Demo rate','approved':False}],'voucherBook':[]}
        self.before=deepcopy(self.state)
        self.reads=0
        outer=self
        class FixtureStore:
            async def read(self):
                outer.reads+=1
                return outer.state,'fixture'
            async def write(self,*a): raise AssertionError('Read-only routes must not write')
        async def managed(request):
            subject=guard.verify(request,'managed')
            return {'id':subject,'username':'fixture','active':True} if subject else None
        app=FastAPI()
        app.include_router(crm.crm_router(lambda req,role:guard.verify(req,role) is not None,storage=FixtureStore,managed=managed))
        self.client=TestClient(app,base_url='https://testserver')
    def tearDown(self):
        self.client.close()
        for k,v in self.env.items():
            if v is None: os.environ.pop(k,None)
            else: os.environ[k]=v
    def login(self,role):
        res=Response()
        guard.issue(res,role)
        cookie=res.headers['set-cookie'].split(';',1)[0]
        key,value=cookie.split('=',1)
        self.client.cookies.set(key,value,path='/studio')
    def test_anonymous_manager_denied_without_read(self):
        for name in ('orion','ledger'):
            self.assertEqual(self.client.get('/studio/crm/manager/'+name).status_code,401)
        self.assertEqual(self.reads,0)
    def test_shared_staff_denied(self):
        self.login('staff')
        for name in ('orion','ledger'):
            self.assertEqual(self.client.get('/studio/crm/manager/'+name).status_code,401)
        self.assertEqual(self.reads,0)
        html=self.client.get('/studio/crm').text
        self.assertNotIn('/studio/crm/manager/orion',html)
        self.assertNotIn('/studio/crm/manager/ledger',html)
    def test_managed_staff_denied(self):
        self.login('managed')
        for name in ('orion','ledger'):
            self.assertEqual(self.client.get('/studio/crm/manager/'+name).status_code,401)
        self.assertEqual(self.reads,0)
    def test_forged_admin_cookie_denied(self):
        self.client.cookies.set('wn_admin','forged',path='/studio')
        self.assertEqual(self.client.get('/studio/crm/manager/ledger').status_code,401)
        self.assertEqual(self.reads,0)
    def test_admin_reports_private_readonly_and_escaped(self):
        self.login('admin')
        home=self.client.get('/studio/crm').text
        self.assertIn('/studio/crm/manager/orion',home)
        self.assertIn('/studio/crm/manager/ledger',home)
        for name in ('orion','ledger'):
            r=self.client.get('/studio/crm/manager/'+name)
            self.assertEqual(r.status_code,200)
            self.assertIn('no-store',r.headers['cache-control'])
            self.assertEqual(r.headers['x-frame-options'],'DENY')
            self.assertIn("default-src 'none'",r.headers['content-security-policy'])
            self.assertEqual(self.client.post('/studio/crm/manager/'+name).status_code,405)
        r=self.client.get('/studio/crm/manager/orion')
        self.assertIn('&lt;supplier&gt;',r.text)
        self.assertNotIn('<supplier>',r.text)
        self.assertEqual(self.state,self.before)
        self.assertEqual(self.reads,3)
    def test_invalid_manager(self):
        self.login('admin')
        self.assertEqual(self.client.get('/studio/crm/manager/unknown').status_code,404)
        self.assertEqual(self.reads,0)

if __name__=='__main__':
    unittest.main()
