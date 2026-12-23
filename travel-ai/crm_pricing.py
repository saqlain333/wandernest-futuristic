"""Amounts are rounded per line, in the selected selling currency."""
import re
from datetime import date, timedelta
from decimal import Decimal as D, ROUND_HALF_UP, InvalidOperation
from typing import Literal
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field, field_validator
from crm_rates import BALI, BKK, HKT, THAI_REGIONS, REGIONS, KINDS, BASES, CURRENCY


def uid():
    return uuid4().hex[:24]


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, str_max_length=1600, allow_inf_nan=False)

    @field_validator('rate','child','infant','markup','paid','tax',check_fields=False)
    @classmethod
    def is_amount(cls, v):
        if v != '' and (not v.replace('.','',1).isascii() or not v.replace('.','',1).isdigit()
                        or len(v)>18 or len(v.partition('.')[2])>4 or D(v)>D('1e12')):
            raise ValueError('Invalid amount')
        return v

    @field_validator('arrival','follow','start','end','expires','bookingStart','bookingEnd',check_fields=False)
    @classmethod
    def date_text(cls,v):
        if v and (date.fromisoformat(v).isoformat()!=v or not 2000<=date.fromisoformat(v).year<=2199):
            raise ValueError('Invalid date')
        return v

    @field_validator('region','category','basis','currency','base',check_fields=False)
    @classmethod
    def valid_choice(cls,v,info):
        if v not in dict(region=REGIONS,category=KINDS,basis=BASES,currency=CURRENCY,base=CURRENCY)[info.field_name]:
            raise ValueError('Unknown option')
        return v


class Vehicle(Record):
    name: str = Field(min_length=1,max_length=60)
    capacity: int = Field(ge=0,le=500)
    rate: str = Field(min_length=1)


class Item(Record):
    name: str = Field(default='', max_length=300)
    category: str = 'Activity'
    basis: str = 'Person'
    currency: str = 'THB'
    rate: str = ''
    child: str = ''
    infant: str = ''
    supplier: str = Field(default='',max_length=100)
    city: str = Field(default='',max_length=100)


class Rate(Item):
    id: str = Field(default_factory=uid,pattern='^[a-z0-9]{24}$')
    region: str
    approved: bool = False
    source: str = 'Manual'
    start: str = ''
    end: str = ''
    fleet: list[Vehicle] = Field(default_factory=list,max_length=10)
    minimum: int = Field(default=1,ge=1,le=500)
    slot: str = ''
    note: str = ''
    bookingStart: str = ''
    bookingEnd: str = ''
    maxRooms: int = Field(default=500,ge=1,le=500)
    market: str = Field(default='',max_length=100)


class Line(Item):
    day: int = Field(default=1,ge=1,le=366)
    qty: int = Field(default=1,ge=1,le=500)
    nights: int = Field(default=1,ge=1,le=365)
    capacity: int = Field(default=0,ge=0,le=500)
    vehicle: str = ''
    rateId: str = Field(default='',max_length=60)
    separate: bool = False
    occupancy: str = ''
    label: str = Field(default='',max_length=220)


class Stop(Record):
    city: str = Field(min_length=1,max_length=60)
    nights: int = Field(ge=1,le=365)


class Agent(Record):
    id: str = Field(default_factory=uid,pattern='^[a-z0-9]{24}$')
    agency: str = Field(min_length=1,max_length=110)
    person: str = Field(default='',max_length=90)
    phone: str = Field(default='',max_length=40)
    email: str = Field(default='',max_length=140)
    city: str = Field(default='',max_length=80)
    channel: Literal['B2B','B2C']='B2B'


class Job(Record):
    pendingDetails: bool = False
    paxKnown: bool = False
    agentId: str = Field(default='',pattern='^([a-z0-9]{24})?$')
    enquiry: str = Field(default='',max_length=12000)
    source: str = Field(default='',max_length=40)
    airportMode: str = Field(default='',max_length=40)
    hotelMode: str = Field(default='',max_length=40)
    tourMode: str = Field(default='',max_length=40)
    scope: str = Field(default='',max_length=40)
    stops: list[Stop] = Field(default_factory=list,max_length=40)
    id: str = Field(default_factory=uid,pattern='^[a-z0-9]{24}$')
    reference: str = Field(default='',max_length=40)
    agent: str = Field(default='',max_length=110)
    contact: str = Field(default='',max_length=140)
    channel: str = 'B2B'
    notes: str = ''
    follow: str = ''
    arrival: str = ''
    expires: str = ''
    nights: int = Field(default=5,ge=1,le=365)
    adults: int = Field(default=2,ge=1,le=500)
    children: int = Field(default=0,ge=0,le=500)
    infants: int = Field(default=0,ge=0,le=500)
    ages: str = ''
    region: str
    base: str
    fx: dict[str,str] = Field(default_factory=dict,max_length=15)
    markup: str = ''
    mode: Literal['Percent','Booking','Paying pax'] = 'Percent'
    tax: str = ''
    terms: str = ''
    lines: list[Line] = Field(default_factory=list,max_length=250)


def money(value):
    return value.quantize(D('.01'), rounding=ROUND_HALF_UP)


def amount(val):
    if not val:
        raise ValueError()
    return D(val)


def fx_rate(job,cur):
    if job.base==cur:
        return D(1)
    raw = job.fx.get(cur,'')
    if len(raw)>18 or not raw.replace('.','',1).isdigit():
        raise ValueError()
    fx = D(raw)
    if not D('0.000000001')<=fx<=D('10000000'):
        raise ValueError()
    return fx


# User-confirmed Thailand allocation: fill 10-seat vans, then choose a
# 3-seat sedan, 4-seat Innova/SUV, or a further van for the remainder.
THAI_VEHICLE_LABELS = {3: 'Sedan', 4: 'Innova / SUV', 10: 'Commuter Van'}

def thai_mix(pax, minimum, rates_by_capacity, phuket=False):
    van, sedan = (8, 2) if phuket else (10, 3)
    labels = {8:'Van', 4:'SUV', 2:'Sedan'} if phuket else THAI_VEHICLE_LABELS
    vans, extra = divmod(pax, van)
    counts = {van: vans, 4: 0, sedan: 0}
    if extra:
        counts[sedan if extra <= sedan else 4 if extra == 4 and not phuket else van] += 1
    # Quantity is the user's minimum number of vehicles, not a number of trips.
    counts[sedan] += max(0, minimum - sum(counts.values()))
    used = [(cap, count) for cap, count in counts.items() if count]
    value = sum(amount(rates_by_capacity[cap]) * count for cap, count in used)
    detail = ' + '.join(f'{count} × {labels[cap]} ({rates_by_capacity[cap]} each)'
                        for cap, count in used)
    return value, detail


def standard_thai_fleet(fleet, phuket=False):
    # Other supplier fleets (coaches, different capacities, missing rates)
    # continue to use their own actual vehicle data and manual overrides.
    by_capacity = {cap: [v.rate for v in fleet if v.capacity == cap] for cap in ((2,4,8) if phuket else THAI_VEHICLE_LABELS)}
    if all(len(options) == 1 for options in by_capacity.values()):
        return {cap: options[0] for cap, options in by_capacity.items()}
    return None


TIGER_TIER_SLOTS = {f'hkt-{n}' for n in range(272,281)}
TIGER_TICKET = re.compile(r'\b(?:tiger (?:park|kingdom|smallest|small|medium|big|large|giant|newborn)|(?:smallest|small|medium|big|large|giant|newborn) tiger)\b',re.I)
OTHER_TIER = re.compile(r'\b(?:small|medium|big|large|giant|newborn)\b',re.I)


def family_tiger(job):
    ages=[a.strip() for a in job.ages.split(',') if a.strip()]
    return bool(job.infants or job.children and (len(ages)!=job.children or
        any(not a.isdigit() or len(a)>2 or int(a)<=16 or int(a)>17 for a in ages)))


def tiger_ticket(service):
    return service.category=='Activity' and (getattr(service,'slot','') in TIGER_TIER_SLOTS or TIGER_TICKET.search(service.name))


def smallest_tiger(service):
    slot=getattr(service,'slot','')
    return service.basis=='Person' and tiger_ticket(service) and (slot=='hkt-277' or
        slot not in TIGER_TIER_SLOTS and re.search(r'\bsmallest\b',service.name,re.I) and not OTHER_TIER.search(service.name))


def calculate(job, catalogue, today=None):
    """Resolve linked services from the authoritative tariff, never browser totals."""
    today = today or date.today()
    # Only linked services can contribute to this trip. Validate their current tariff.
    linked = {line.rateId for line in job.lines if line.rateId}
    rates = {r['id']:Rate.model_validate(r) for r in catalogue if r['id'] in linked}
    pax = job.adults+job.children+job.infants
    paying = pax-job.infants
    errors, rows, categories = [], [], {}
    if job.pendingDetails:
        errors.append('Complete the enquiry first.')
    if job.stops and sum(stop.nights for stop in job.stops)!=job.nights:
        errors.append('Match route nights to the trip duration.')
    if not job.agent:
        errors.append('Add an agent or guest name.')
    if not job.arrival:
        errors.append('Choose the arrival date.')
    if not job.lines:
        errors.append('Add a service to calculate the trip.')
    if job.expires and (job.expires<today.isoformat() or (job.arrival and job.expires>job.arrival)):
        errors.append('Quote validity must end between today and arrival.')
    if job.arrival and job.arrival<today.isoformat():
        errors.append('Choose a current or future travel date.')
    if job.markup=='':
        errors.append('Set markup. Enter 0 for no markup.')
    ages = [a.strip() for a in job.ages.split(',') if a.strip()]
    if job.children and (len(ages)!=job.children or any(not a.isdigit() or len(a)>2 or int(a)>17 for a in ages)):
        errors.append('Enter one age per child, separated by commas.')
    services = [(line,rates.get(line.rateId) or line) for line in job.lines]
    disposal_days = {l.day for l,s in services if s.category=='Disposal' and s.basis=='Vehicle'}
    route=[stop.city.casefold() for stop in job.stops for _ in range(stop.nights)]
    # Validate the structured enquiry against actual priced lines, rather than
    # trusting AI text to preserve required inclusions.
    mode_required = ('Private (PVT)', 'Shared (SIC)', 'Mixed')
    airports = {l.day for l,t in services if t.category=='Airport'}
    if job.airportMode in mode_required:
        if 1 not in airports or job.nights+1 not in airports:
            errors.append('Add required arrival and departure airport transfers.')
    elif job.airportMode=='Not required' and airports:
        errors.append('Airport transfers were excluded; remove them or update the enquiry.')
    hotels = [(l,t) for l,t in services if t.category=='Hotel']
    if job.scope=='Include hotels':
        covered={d for l,t in hotels for d in range(l.day,l.day+l.nights)}
        if covered!=set(range(1,job.nights+1)):
            errors.append('Hotel-inclusive package needs accommodation for every night.')
    elif job.scope=='Land only · no hotel' and hotels:
        errors.append('Land-only package excludes hotels; remove them or update the enquiry.')
    if job.hotelMode=='Not required' and any(t.category=='Inter-hotel' for l,t in services):
        errors.append('Hotel transfers were excluded; remove them or update the enquiry.')
    if job.tourMode=='Not required' and any(t.category=='Disposal' or (t.category=='Transfer' and re.search(r'tour|sightseeing|private pickup and drop',t.name,re.I)) for l,t in services):
        errors.append('Sightseeing transfers were excluded; remove them or update the enquiry.')
    if job.hotelMode in mode_required and route:
        # A domestic flight connection uses airport rides, not an invented road tariff.
        for d in range(2,len(route)+1):
            if route[d-1]!=route[d-2] and not (any(l.day==d and t.category=='Inter-hotel' for l,t in services)
                    or sum(l.day==d and t.category=='Airport' for l,t in services)>=2):
                errors.append('Add hotel transfer or both flight-connection rides on day '+str(d)+'.')
    # The imported TSA road tariff explicitly excludes its mandatory daily
    # operations fee. Do not approve a package that silently drops that fee.
    road_suppliers={t.supplier for l,t in services if isinstance(t,Rate) and
                    t.region=='Vietnam' and t.source.startswith('3.ROAD') and t.basis=='Vehicle'}
    for supplier in road_suppliers:
        fee_ids={r['id'] for r in catalogue if r.get('slot')=='tsa-operations' and r.get('supplier')==supplier}
        if fee_ids and sum(l.qty for l,t in services if l.rateId in fee_ids)<job.nights+1:
            errors.append('Add the supplier operations and daily water fee for all travel days.')
    seen, bundled = set(), set()
    total = D(0)
    for i,(line,s) in enumerate(services):
        issues = []
        if job.region in THAI_REGIONS and family_tiger(job) and (tiger_ticket(s) or tiger_ticket(line) or s.category=='Activity' and TIGER_TICKET.search(line.label)):
            if not smallest_tiger(s) or line.label and OTHER_TIER.search(line.label):
                issues.append('Family tiger visit: select Smallest Tiger tickets for every guest.')

        included = (job.region==BALI and s.category=='Inter-hotel' and not line.separate
                    and line.day in disposal_days)
        start = date.fromisoformat(job.arrival)+timedelta(days=line.day-1) if job.arrival else None
        last = line.day+(line.nights-1 if s.basis=='Room/night' else 0)
        name = line.label or s.name
        if isinstance(s,Rate) and (not line.label or line.label==s.name) and re.search(r'\d+\s*[,/]\s*\d+|\b(?:THB|IDR|USD)\s*\d|=\s*\d',s.name,re.I):
            issues.append('Please enter a guest description without embedded prices')
        if not name:
            issues.append('Missing name')
        if line.day>job.nights+1 or (s.basis=='Room/night' and last>job.nights):
            issues.append('Outside trip dates')
        if line.rateId and line.rateId not in rates:
            rows.append(dict(amount=None,detail='Select a current rate',included=False,
                             issues=['Re-select missing rate'],category=line.category,currency=line.currency,
                             day=line.day,name=name,net=None))
            continue
        if isinstance(s,Rate) and s.region!=job.region and not (
                job.region in THAI_REGIONS and s.region in THAI_REGIONS):
            issues.append('Wrong destination')
        if s.category=='Hotel' and s.basis!='Room/night':
            issues.append('Select room/night for hotels')
        if s.category=='Disposal' and s.basis!='Vehicle':
            issues.append('Select vehicle for disposal')
        if route and s.category=='Inter-hotel' and 1<=line.day<=len(route)+1:
            named=[d+1 for d in range(1,len(route)) if route[d]!=route[d-1]
                   and all(c in name.casefold() for c in (route[d-1],route[d]))]
            if named and line.day not in named:
                issues.append('Match inter-hotel transfer to city change day '+', '.join(map(str,named)))
        if s.category=='Hotel' and route:
            city=(line.city or s.city).casefold()
            if not city or any(c!=city for c in route[line.day-1:last]):
                issues.append('Match hotel city and nights to route or split the stay')
        if s.category=='Hotel' and not line.occupancy:
            issues.append('Specify room & occupancy')
        if isinstance(s,Rate) and s.category=='Hotel' and s.source.startswith('Hotel contract · '):
            if not (s.start and s.end and s.start<=s.end and start):
                issues.append('Contract hotel requires valid stay dates')
            if job.channel!='B2B':
                issues.append('Private wholesale contract: B2B package only')
            if s.bookingStart and today.isoformat()<s.bookingStart or s.bookingEnd and today.isoformat()>s.bookingEnd:
                issues.append('Booking date outside hotel promotion window')
            if s.bookingEnd and job.expires and job.expires>s.bookingEnd:
                issues.append('Quotation validity exceeds hotel booking deadline')
            if line.qty>s.maxRooms:
                issues.append('Hotel contract room limit exceeded; request group rate')
            if job.children or job.infants:
                issues.append('Confirm child/infant rooming and supplements with supplier; use confirmed manual rate')
        if included:
            if line.day in bundled:
                issues.append('Review multiple hotel moves')
            bundled.add(line.day)
        if not included and isinstance(s,Rate):
            # Supplier-sheet and manually entered prices are usable immediately.
            # Respect any explicit validity dates without inventing dates for undated rates.
            if (s.start or s.end) and (not start or
                    (s.start and start.isoformat()<s.start) or
                    (s.end and (start+timedelta(days=last-line.day)).isoformat()>s.end)):
                issues.append('Check validity on service date')
            if not s.approved and 'Conflicting duplicate' in s.note:
                issues.append('Conflicting supplier prices; select or edit the correct rate')
            if paying<s.minimum:
                issues.append('Minimum '+str(s.minimum)+' paying guests')
            if job.children and job.region==BALI and s.basis=='Person' and (
                job.adults<2 or any(not a.isdigit() or len(a)>2 or not 3<=int(a)<=11 for a in ages)):
                issues.append('Bali child rate needs 2 adults and ages 3–11')
        key=(line.day, s.category, line.rateId or s.name.lower(),line.occupancy)
        if key in seen:
            issues.append('Duplicate service. Combine quantities.')
        seen.add(key)
        if s.category=='Disposal' and job.region==BALI and sum(
                other.category=='Disposal' and l.day==line.day for l,other in services)>1:
            issues.append('Use one disposal row per day')
        detail, value, converted = '', None, None
        try:
            if any(i.startswith('Family tiger visit:') for i in issues):
                raise ValueError()
            if isinstance(s,Rate) and s.category=='Hotel' and s.source.startswith('Hotel contract · ') and any(
                    'validity' in i or 'stay dates' in i or 'Booking date' in i or
                    'wholesale contract' in i or 'room limit' in i for i in issues):
                raise ValueError()
            if included:
                detail='Included with vehicle disposal'
                value=D(0)
            elif s.basis=='Vehicle':
                fleet=s.fleet if isinstance(s,Rate) else []
                phuket = isinstance(s,Rate) and s.region==HKT and s.source.startswith('CT-YK')
                thai_rates = standard_thai_fleet(fleet, phuket) if job.region in THAI_REGIONS and not line.vehicle else None
                if thai_rates:
                    value, detail = thai_mix(pax, line.qty, thai_rates, phuket)
                elif fleet:
                    known=sorted([x for x in fleet if x.capacity],key=lambda x:x.capacity)
                    auto=next((x for x in known if x.capacity>=pax),known[-1] if known else None)
                    car=next((x for x in fleet if x.name==line.vehicle),None) if line.vehicle else auto
                    if not car:
                        issues.append('Choose vehicle and confirm capacity')
                        raise ValueError()
                    vehicle,cap,unit=car.name,car.capacity or line.capacity,car.rate
                else:
                    vehicle,cap,unit=line.vehicle or 'Private car',line.capacity,s.rate
                if not thai_rates:
                    if not cap:
                        issues.append('Confirm vehicle capacity')
                        raise ValueError()
                    count=max(line.qty,(pax+cap-1)//cap)
                    value=amount(unit)*count
                    detail=f'{vehicle} × {count} · {unit} each'
            elif s.basis=='Person':
                charges=[(job.adults,s.rate,'adult'),(job.children,s.child,'child'),(job.infants,s.infant,'infant')]
                missing=[k for n,r,k in charges if n and r=='']
                if missing:
                    issues.append('Missing '+'/'.join(missing)+' price')
                    raise ValueError()
                value=sum(n*amount(r) for n,r,k in charges if n)*line.qty
                detail=' + '.join(f'{n*line.qty} × {r}' for n,r,k in charges if n)
            elif s.category=='Transfer' and s.basis=='Unit' and isinstance(s,Rate) and (
                    'verify capacity' in s.note.casefold() or 'private pickup and drop' in s.name.casefold()):
                # The user confirmed that Bangkok/Pattaya's flat PVT pickup
                # tariff is the SAME per vehicle for all three standard sizes.
                # Do not extend this pricing assumption to other suppliers/regions.
                if job.region in THAI_REGIONS and s.region==BKK and not line.capacity:
                    value, detail = thai_mix(pax, line.qty, dict.fromkeys(THAI_VEHICLE_LABELS, s.rate))
                else:
                    if not line.capacity and pax>3:
                        issues.append('Confirm seats per pickup vehicle for this group')
                        raise ValueError()
                    count=max(line.qty,(pax+line.capacity-1)//line.capacity if line.capacity else 1)
                    value=amount(s.rate)*count
                    detail=f'{count} vehicle(s) × {s.rate}'
            elif s.basis=='Room/night':
                value=amount(s.rate)*line.qty*line.nights
                detail=f'{line.qty} room × {line.nights} nights × {s.rate}'
            else:
                value=amount(s.rate)*line.qty
                detail=f'{line.qty} × {s.rate}'
            converted=money(value*fx_rate(job,s.currency)) if value else D('0.00')
        except (ValueError,InvalidOperation):
            if not any(i.startswith('Family tiger visit:') for i in issues):
                issues.append('Missing rate or capacity' if value is None else 'Set exchange rate for '+s.currency)
        if converted is not None:
            total+=converted
            categories[s.category]=categories.get(s.category,D(0))+converted
        rows.append(dict(amount=str(converted) if converted is not None else None,detail=detail,
                         included=included,issues=issues,category=s.category,currency=s.currency,
                         day=line.day,name=name,net=str(value) if value is not None else None))
    warnings=[]
    if road_suppliers:
        warnings.append('TSA road rates exclude VAT and applicable peak, mountain-road, single-service, early/late and driver supplements. Confirm and enter any applicable extras.')
    if job.enquiry:
        from crm_history import services as named_activities
        region='Thailand' if job.region in THAI_REGIONS else job.region
        explicit=set()
        for part in re.split(r'[;\n]',job.enquiry):
            if not re.search(r'\b(?:no|not|without|exclude|optional|or)\b',part,re.I):
                explicit.update(named_activities(region,part))
        matched=set(named_activities(region,' '.join((l.label or l.name)+' '+t.name for l,t in services)))
        missing=sorted(explicit-matched-{stop.city for stop in job.stops})
        if missing:
            warnings.append('Check original enquiry: '+', '.join(missing)+' not recognized in costing.')
    unpriced=any(r['amount'] is None for r in rows)
    if total<=0:
        errors.append('Trip cost must be positive.')
    mark=D(job.markup or '0')
    profit=money(mark*total/100 if job.mode=='Percent' else mark*(paying if job.mode=='Paying pax' else 1))
    sale=total+profit+D(job.tax or '0')
    issue_count=sum(bool(r['issues']) for r in rows)
    return dict(rows=rows,errors=errors,warnings=warnings,count=issue_count,ready=not errors and not issue_count,
                categories={k:str(v) for k,v in categories.items()},subtotal=str(total),
                selling=None if unpriced or job.markup=='' else str(money(sale)),
                profit=None if unpriced or job.markup=='' else str(profit),
                perPax=None if unpriced or job.markup=='' else str(money(sale/paying)),paying=paying)

