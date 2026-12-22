import os, sys, unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch, AsyncMock
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from crm_pricing import Job, Rate, Line
from crm_store import Store
from auth_store import StaffStore
from app import app

ORIGIN='https://crm.test'
HEADERS={'Origin':ORIGIN,'X-WN-CRM':'1'}

class StaffPermissions(unittest.TestCase):
    def test_crm_staff_and_admin_permissions(self):
        rate=Rate(id='a'*24,region='Bali',name='Ticket',supplier='Test supplier',rate='100',currency='IDR',approved=True).model_dump()
        state={'rates':[rate],'jobs':[],'agents':[],'learningRules':[]}
        revision='r1'
        async def read(_):return deepcopy(state),revision
        async def write(_,value,rev):
            nonlocal state,revision
            assert rev==revision
            state=deepcopy(value);revision+='x';return revision
        async def backup(*args):pass
        with patch.dict(os.environ,VOUCHER_ADMIN_USER='testadmin',VOUCHER_ADMIN_PASSWORD='test-admin-password',VOUCHER_STUDIO_USER='teststaff',VOUCHER_STUDIO_PASSWORD='test-staff-password',AUTH_GITHUB_TOKEN='test-only'),patch.object(Store,'__init__',return_value=None),patch.object(Store,'read',read),patch.object(Store,'write',write),patch.object(Store,'backup',backup),patch.object(StaffStore,'__init__',return_value=None),patch.object(StaffStore,'authenticate',new=AsyncMock(return_value='b'*24)),patch.object(StaffStore,'list',new=AsyncMock(return_value=[{'id':'b'*24,'active':True,'username':'employee'}])) as people:
            client=TestClient(app,base_url=ORIGIN)
            self.assertEqual(client.get('/studio/crm',follow_redirects=False).status_code,303)
            self.assertEqual(client.get('/studio/crm/data').status_code,401)
            def login(role,user,password):
                result=client.post('/studio/login',headers={'Origin':ORIGIN},data={'username':user,'password':password,'role':role,'target':'crm'},follow_redirects=False)
                self.assertEqual(result.status_code,303)
                self.assertEqual(result.headers['location'],'/studio/crm')
            def call(action,**fields):
                return client.post('/studio/crm/api',headers=HEADERS,json={'action':action,'revision':revision,**fields})
            for user,pw in [('teststaff','test-staff-password'),('employee','individual-password')]:
                login('staff',user,pw)
                page=client.get('/studio/crm')
                self.assertEqual(page.status_code,200)
                self.assertIn('<strong>Staff</strong>',page.text)
                data=client.get('/studio/crm/data').json()
                self.assertEqual(data['accessRole'],'staff')
                self.assertEqual(data['rates'],[rate])
                self.assertNotIn('learningRules',data)
                for action in ['editRate','importRates','approveRates','deleteRate','saveLearningRule']:
                    self.assertEqual(call(action,rates=[{**rate,'rate':'1'}]).status_code,403,action)
                blocked=client.post('/studio/crm/api?supplier=Test',headers={**HEADERS,'Content-Type':'application/octet-stream'},content=b'invalid')
                self.assertEqual(blocked.status_code,403)
                self.assertEqual(client.get('/studio/crm/security').status_code,401)
                self.assertEqual(client.get('/studio/crm/staff-report').status_code,401)
                self.assertEqual(client.get('/studio/crm/staff-report/export').status_code,401)
                self.assertEqual(client.get('/studio/admin/users',follow_redirects=False).status_code,303)
                self.assertEqual(client.get('/studio/crm/classic',follow_redirects=False).status_code,303)
                self.assertEqual(client.post('/studio/crm/api',json={'action':'calculate'}).status_code,403)
                job=Job(agent='Test agent',region='Bali',base='IDR',arrival='2027-01-01',nights=1,adults=2,lines=[Line(rateId=rate['id'],name='Ticket',rate='1')]).model_dump()
                result=call('calculate',job=job)
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(result.json()['rows'][0]['net'],'200')
                saved=call('save',job=job,status='Costing')
                self.assertEqual(saved.status_code,200,saved.text)
                self.assertEqual(saved.json()['accessRole'],'staff')
                self.assertNotIn('staffEvents',saved.json()['jobs'][0])
                self.assertTrue(state['jobs'][0]['staffEvents'])
                self.assertEqual(state['rates'],[rate])
            people.return_value=[]
            self.assertEqual(client.get('/studio/crm/data').status_code,401)
            self.assertEqual(call('calculate',job=job).status_code,401)
            self.assertEqual(client.post('/studio/crm/plan',headers=HEADERS,json={'text':'2 nights Bali','region':'Bali'}).status_code,401)
            login('admin','testadmin','test-admin-password')
            self.assertEqual(client.get('/studio/crm/data').json()['accessRole'],'admin')
            self.assertEqual(client.get('/studio/crm/security').status_code,200)
            report=client.get('/studio/crm/staff-report?start=2020-01-01&end=2099-01-01')
            self.assertEqual(report.status_code,200,report.text)
            rows=report.json()['rows']
            self.assertEqual(sum(r['enquiries'] for r in rows),2)
            self.assertEqual(sum(r['costings'] for r in rows),2)
            self.assertEqual(client.get('/studio/crm/staff-report/export').status_code,200)
            self.assertEqual(call('editRate',rates=[{**rate,'rate':'200'}]).status_code,200)
            self.assertEqual(state['rates'][0]['rate'],'200')
