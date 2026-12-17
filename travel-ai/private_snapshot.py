"""Versioned, encrypted restore copies in the private store, separate from active paths."""
import base64
import json
import zlib
from cryptography.fernet import Fernet
import studio_security as guard


async def ensure_private(client, root, headers):
    response=await client.get(root,headers=headers)
    response.raise_for_status()
    if response.json().get('private') is not True:
        raise ValueError('Private repository required')


async def snapshot(client,root,headers,kind,content,revision,key):
    # Only the caller's verified private repository may receive a copy.
    if kind not in ('crm','staff','pickups'):
        raise ValueError('Unsupported backup')
    url=root+'/contents/backups/'+kind+'.enc'
    old=await client.get(url,headers=headers,params={'ref':'main'})
    cipher=Fernet(key)
    body={'message':'Refresh encrypted '+kind+' restore point','branch':'main'}
    if old.status_code!=404:
        old.raise_for_status()
        entry=old.json()
        body['sha']=entry['sha']
        try:
            if json.loads(zlib.decompress(cipher.decrypt(base64.b64decode(entry['content']))))['revision']==revision:
                return
        except Exception:
            guard.audit(kind+' restore point unreadable',actor='system',status=503,alert=True)
            raise
    value=json.dumps({'revision':revision,'kind':kind,'records':content},separators=(',',':'),ensure_ascii=False).encode()
    token=cipher.encrypt(zlib.compress(value))
    if len(token)>950000:
        raise ValueError('Backup size limit reached')
    body['content']=base64.b64encode(token).decode()
    saved=await client.put(url,headers=headers,json=body)
    saved.raise_for_status()
    result=await client.get(url,headers=headers,params={'ref':saved.json()['commit']['sha']})
    result.raise_for_status()
    decoded=cipher.decrypt(base64.b64decode(result.json()['content']))
    if zlib.decompress(decoded)!=value:
        raise ValueError('Restore check failed')
    guard.audit(kind+' encrypted backup verified',actor='system')
