"""An encrypted, versioned workspace in the existing private operations store."""
import base64
import json
import os
import re
import zlib

import httpx
from private_snapshot import ensure_private, snapshot
import studio_security as guard
from cryptography.fernet import Fernet

PATH = 'crm/workspace.enc'


class Conflict(Exception):
    pass


class TooLarge(Exception):
    pass


def pack(state, key):
    raw=json.dumps(state,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
    token=Fernet(key).encrypt(zlib.compress(raw))
    if len(token)>930_000 or len(raw)>12_000_000:
        raise TooLarge()
    return token


def unpack(token,key):
    data=json.loads(zlib.decompress(Fernet(key).decrypt(token)))
    if not isinstance(data.get('jobs'),list) or not isinstance(data.get('rates'),list):
        raise ValueError('Wrong workspace')
    return data


class Store:
    def __init__(self):
        repo=os.environ['AUTH_GITHUB_REPO']
        if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo):
            raise ValueError('Invalid repo')
        self.key=os.environ['CRM_DATA_KEY'].encode()
        self.root='https://api.github.com/repos/'+repo
        self.url=self.root+'/contents/'+PATH
        self.headers={'Authorization':'Bearer '+os.environ['AUTH_GITHUB_TOKEN'],
                      'Accept':'application/vnd.github+json','Cache-Control':'no-cache'}

    async def read(self):
        async with httpx.AsyncClient(headers=self.headers,timeout=18) as client:
            result=await client.get(self.url,params={'ref':'main'})
            result.raise_for_status()
            data=result.json()
            return unpack(base64.b64decode(data['content']),self.key),data['sha']

    async def backup(self,state,revision):
        try:
            async with httpx.AsyncClient(headers=self.headers,timeout=18) as client:
                await ensure_private(client,self.root,self.headers)
                await snapshot(client,self.root,self.headers,'crm',state,revision,self.key)
        except Exception:
            guard.audit('CRM backup failed',actor='system',status=503,alert=True)

    async def write(self,state,revision):
        if not re.fullmatch('[a-f0-9]{40}',revision):
            raise Conflict()
        token=pack(state,self.key)
        async with httpx.AsyncClient(headers=self.headers,timeout=20) as client:
            await ensure_private(client,self.root,self.headers)
            result=await client.put(self.url,json={
                'branch':'main','message':'Save encrypted CRM workspace','sha':revision,
                'content':base64.b64encode(token).decode()
            })
            if result.status_code in (409,422):
                raise Conflict()
            result.raise_for_status()
            return result.json()['content']['sha']

