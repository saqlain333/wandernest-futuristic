"""Private confirmed voucher register. Money is stored in integer hundredths."""
from datetime import date
from decimal import Decimal
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from crm_pricing import Agent


class Booking(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(pattern='^[a-f0-9]{32}$')
    version: int = Field(ge=0)
    company: str = Field(min_length=1,max_length=110)
    person: str = Field(default='',max_length=90)
    booked: date
    currency: Literal['INR','THB','USD','IDR']
    pax: int = Field(ge=1,le=5000)
    selling: str
    purchasing: str
    sellUnit: Literal['Total','Per person']
    buyUnit: Literal['Total','Per person']
    fields: dict[str,str]
    hotels: list[list[str]] = Field(max_length=100)
    messages: dict[str,str] = Field(default_factory=dict)
    owners: list[str] = Field(default_factory=list)


def cents(amount,unit,pax):
    if not re.fullmatch(r'[0-9]{1,12}(?:[.][0-9]{1,2})?',amount):
        raise ValueError('Enter amounts with up to two decimal places.')
    total=int(Decimal(amount)*100)*(pax if unit=='Per person' else 1)
    if total>99999999999999:
        raise ValueError('Amount too large.')
    return total


def summary(row):
    return {k:v for k,v in row.items() if k not in ('fields','hotels','messages','owners','reportOwner')}


def record(state,payload,actor,now,admin,report_actor=None):
    rows=state.setdefault('voucherBook',[])
    old=next((r for r in rows if r['id']==payload.get('id')),None)
    if (old and old['version']!=payload.get('version')) or (not old and payload.get('version')!=0):
        raise ValueError('Booking changed. Open the latest version before editing.')
    if old and not admin and old['actor']!=actor:
        raise ValueError('Only the original user or admin can edit this booking.')
    if payload.get('cancel') is True:
        if not old or not admin:
            raise ValueError('Admin access required.')
        old.update(cancelled=True,version=old['version']+1,updated=now.isoformat())
        return old
    if old and old['cancelled']:
        raise ValueError('Cancelled booking. Use Duplicate for a new booking.')
    b=Booking.model_validate(payload)
    f=b.fields
    if set(f)-set('guest reference pax destination arrival departure format flight0 flight1 flight2 flight3 flight4 flight5 itinerary contact notes'.split()):
        raise ValueError('Unknown voucher field.')
    if any(not f.get(k,'').strip() for k in ('guest','reference','pax','destination')):
        raise ValueError('Complete the voucher before saving.')
    arrival, departure = date.fromisoformat(f['arrival']), date.fromisoformat(f['departure'])
    if departure <= arrival or any(len(h)!=6 for h in b.hotels):
        raise ValueError('Check travel dates and hotel details.')
    for h in b.hotels:
        if not arrival <= date.fromisoformat(h[1]) < date.fromisoformat(h[2]) <= departure:
            raise ValueError('Check hotel dates against travel dates.')
    if b.booked>now.date():
        raise ValueError('Confirmation date cannot be in the future.')
    company=' '.join(b.company.split())
    agents=state.setdefault('agents',[])
    match=next((a for a in agents if a['agency'].casefold()==company.casefold() and a['channel']=='B2B'),None)
    if match:
        company=match['agency']
    signature=(company,f['guest'],f['arrival'],f['reference'])
    if any(r is not old and not r['cancelled'] and all(r[k].casefold()==v.casefold() for k,v in zip(
            ('company','guest','arrival','reference'),signature)) for r in rows):
        raise ValueError('Already registered. Edit the original or use a distinct reference.')
    row=dict(b.model_dump(mode='json'),guest=f['guest'],arrival=f['arrival'],departure=f['departure'],
             destination=f['destination'],reference=f['reference'],actor=old['actor'] if old else actor,
             created=old['created'] if old else now.isoformat(),updated=now.isoformat(),cancelled=False,
             sale=cents(b.selling,b.sellUnit,b.pax),cost=cents(b.purchasing,b.buyUnit,b.pax))
    row.update(company=company,version=b.version+1)
    if old and old.get("reportOwner"):
        row["reportOwner"]=old["reportOwner"]
    elif not old and report_actor:
        row["reportOwner"]=report_actor
    if not match:
        agents.append(Agent(agency=company,person=b.person).model_dump())
    if old:
        rows.remove(old)
    rows.insert(0,row)
    return row
