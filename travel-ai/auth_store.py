"""Private repository account storage. No local persistence or plaintext passwords."""
import os, json, base64, hashlib, secrets, hmac, re
import httpx
import asyncio
from private_snapshot import ensure_private, snapshot
import studio_security as guard

def password_hash(password, salt=None):
    salt = salt or "v2-"+secrets.token_hex(16)
    strong=salt.startswith("v2-")
    return salt + ":" + hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt.removeprefix("v2-")), n=65536 if strong else 16384, r=8, p=1,maxmem=96*1024*1024).hex()

def verify_password(password, encoded):
    try:
        return hmac.compare_digest(password_hash(password, encoded.split(":")[0]), encoded)
    except (ValueError, TypeError):
        return False

class StaffStore:
    kind='staff'
    def __init__(self):
        repo = os.environ["AUTH_GITHUB_REPO"]
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            raise ValueError("Invalid repository")
        self.root = "https://api.github.com/repos/" + repo
        self.url = self.root + "/contents/staff/users.json"
        self.headers = {"Authorization": "Bearer " + os.environ["AUTH_GITHUB_TOKEN"], "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

    async def read(self, client):
        r = await client.get(self.url, headers=self.headers, params={"ref":"main"})
        if r.status_code == 404:
            return [], None
        r.raise_for_status()
        data = r.json()
        users = json.loads(base64.b64decode(data["content"]))
        if not isinstance(users, list):
            raise ValueError("Invalid account store")
        return users, data["sha"]

    async def backup(self):
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                await ensure_private(client,self.root,self.headers)
                users,revision=await self.read(client)
                if revision:
                    await snapshot(client,self.root,self.headers,self.kind,users,revision,os.environ['CRM_DATA_KEY'].encode())
        except Exception:
            guard.audit(self.kind+' backup failed',actor='system',status=503,alert=True)

    async def list(self):
        async with httpx.AsyncClient(timeout=15) as client:
            users, _ = await self.read(client)
            return [{k:v for k,v in u.items() if k != "password_hash"} for u in users]

    async def create(self, assigned_to, username, password):
        username = username.strip().lower()
        assigned_to = assigned_to.strip()
        if not re.fullmatch(r"[a-z0-9_.-]{3,40}", username) or username in ("admin","staff") or not 1 <= len(assigned_to) <= 100 or not 8 <= len(password) <= 128 or password.lower() == username:
            raise ValueError("Invalid account details")
        async with httpx.AsyncClient(timeout=15) as client:
            await ensure_private(client,self.root,self.headers)
            for _ in range(3):
                users, sha = await self.read(client)
                if len(users) >= 10 or any(u["username"] == username for u in users):
                    raise ValueError("Account limit or duplicate username")
                user = {"id":secrets.token_hex(16),"assigned_to":assigned_to,"username":username,"password_hash":password_hash(password),"active":True}
                user["reportId"] = user["id"]
                body = {"message":"Update staff account store","branch":"main","content":base64.b64encode(json.dumps(users+[user]).encode()).decode()}
                if sha:
                    body["sha"] = sha
                r = await client.put(self.url,headers=self.headers,json=body)
                if r.status_code in (409,422):
                    continue
                r.raise_for_status()
                await self.backup()
                return {k:v for k,v in user.items() if k != "password_hash"}
            raise RuntimeError("Concurrent update; retry")

    async def authenticate(self, username, password):
        if len(password)>128:
            return None
        async with httpx.AsyncClient(timeout=15) as client:
            users, _ = await self.read(client)
        for user in users:
            if user["username"] == username.strip().lower() and user["active"] and await asyncio.to_thread(verify_password,password,user["password_hash"]):
                return user["id"]
        return None

    async def update(self, uid, action, value=""):
        async with httpx.AsyncClient(timeout=15) as client:
            await ensure_private(client,self.root,self.headers)
            for _ in range(3):
                users, sha = await self.read(client)
                user = next((u for u in users if u["id"] == uid), None)
                if not user:
                    raise ValueError("Unknown account")
                user.setdefault("reportId",user["id"])
                if action == "delete":
                    users.remove(user)
                elif action == "toggle":
                    user["active"] = not user["active"]
                    user["id"] = secrets.token_hex(16)
                elif action == "rename" and 1 <= len(value.strip()) <= 100:
                    user["assigned_to"] = value.strip()
                elif action == "reset" and 8 <= len(value) <= 128 and value.lower() != user["username"]:
                    user["password_hash"] = password_hash(value)
                    user["id"] = secrets.token_hex(16)
                else:
                    raise ValueError("Invalid operation")
                body = {"message":"Update staff account store","branch":"main","sha":sha,"content":base64.b64encode(json.dumps(users).encode()).decode()}
                r = await client.put(self.url, headers=self.headers, json=body)
                if r.status_code in (409,422):
                    continue
                r.raise_for_status()
                await self.backup()
                return
            raise RuntimeError("Concurrent update; retry")

class PickupStore(StaffStore):
    """Shared admin-approved operational defaults; isolated from staff credentials."""
    kind='pickups'
    def __init__(self):
        super().__init__()
        self.url=self.url.rsplit("/",2)[0]+"/activities/pickups.json"

    async def list(self):
        async with httpx.AsyncClient(timeout=10) as client:
            items,_=await self.read(client)
            return items

    async def save(self, entries):
        def key(r):
            return tuple(re.sub(r"[^a-z0-9]+"," ",r[k].lower()).strip() for k in ("destination","city","activity"))
        async with httpx.AsyncClient(timeout=10) as client:
            await ensure_private(client,self.root,self.headers)
            for _ in range(3):
                records,sha=await self.read(client)
                merged={key(r):r for r in records}
                for entry in entries:
                    merged[key(entry)]=entry
                if len(merged)>1000:
                    raise ValueError("Pickup default limit reached")
                body={"message":"Update activity pickup defaults","branch":"main","content":base64.b64encode(json.dumps(list(merged.values()),ensure_ascii=False).encode()).decode()}
                if sha: body["sha"]=sha
                response=await client.put(self.url,headers=self.headers,json=body)
                if response.status_code in (409,422): continue
                response.raise_for_status()
                await self.backup()
                return
            raise RuntimeError("Concurrent pickup update; retry")
