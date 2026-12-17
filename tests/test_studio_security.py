import os
import sys
import json
import base64
import zlib
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from cryptography.fernet import Fernet
from fastapi import Request, Response
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
import studio_security as guard
from auth_store import password_hash, verify_password
from private_snapshot import snapshot, ensure_private


class Controls(unittest.TestCase):
    def test_roles_idle_logout(self):
        with patch.dict(os.environ,VOUCHER_ADMIN_PASSWORD=os.urandom(18).hex(),
                        VOUCHER_STUDIO_PASSWORD=os.urandom(18).hex()):
            response=Response()
            guard.issue(response,'admin')
            pair=response.headers['set-cookie'].split(';')[0].encode()
            req=Request({'type':'http','headers':[(b'cookie',pair)]})
            self.assertTrue(guard.verify(req,'admin'))
            self.assertFalse(guard.verify(req,'staff'))
            with patch('studio_security.time.time',return_value=guard.time.time()+guard.IDLE+1):
                self.assertFalse(guard.verify(req,'admin'))
            guard.logout(req)
            self.assertFalse(guard.verify(req,'admin'))

    def test_threshold(self):
        with patch.object(guard,'limits',{}):
            self.assertTrue(guard.allowed('chat',1,1))
            self.assertFalse(guard.allowed('chat',1,2))
            self.assertTrue(guard.allowed('login',1,2))
            self.assertTrue(guard.allowed('chat',1,61))

    def test_password_compatibility(self):
        value=os.urandom(24).hex()
        for salt in (None,'a'*32):
            self.assertTrue(verify_password(value,password_hash(value,salt)))


class Backups(unittest.IsolatedAsyncioTestCase):
    async def test_restore(self):
        key=Fernet.generate_key()
        saved=[]
        def handle(req):
            if req.url.path=='/repo':
                return httpx.Response(200,json={'private':False})
            if req.method=='PUT':
                saved.append(json.loads(req.content)['content'])
                return httpx.Response(201,json={'commit':{'sha':'b'*40}})
            if not saved:
                return httpx.Response(404)
            return httpx.Response(200,json={'sha':'a'*40,'content':saved[-1]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            root='https://example.invalid/repo'
            with self.assertRaises(ValueError):
                await ensure_private(client,root,{})
            state={'rates':[],'jobs':[{'status':'Enquiry'}]}
            for _ in range(2):
                await snapshot(client,root,{},'crm',state,'a'*40,key)
            self.assertEqual(len(saved),1)
            raw=Fernet(key).decrypt(base64.b64decode(saved[0]))
            self.assertEqual(json.loads(zlib.decompress(raw))['records'],state)
