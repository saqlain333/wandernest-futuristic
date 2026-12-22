"""Read values only, from the supported supplier workbooks. No external links or macros."""
import io
import re
import zipfile
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import date
from hashlib import sha256
from xml.etree import ElementTree as ET

BALI = 'Bali'
BKK = 'Bangkok & Pattaya'
HKT = 'Phuket & Krabi'
THAI_REGIONS = (BKK, HKT, 'Thailand')
REGIONS = (BALI, *THAI_REGIONS, 'Vietnam', 'Cambodia')


def read_workbook(raw):
    """Read flat XLSX tables with bounded decompression. Use cached values only. Never evaluate formulas."""
    with zipfile.ZipFile(io.BytesIO(raw)) as book:
        def xml(path):
            info = book.getinfo(path)
            if info.file_size > 3_000_000:
                raise ValueError("Large sheet")
            data = book.read(info).decode('utf-8-sig')
            if '<!' in data or '\0' in data:
                raise ValueError("Unsupported XML")
            return ET.fromstring(data)

        def strings(node):
            return ' '.join(''.join(t.text or '' for t in node.iterfind('.//{*}t')).split())

        tabs = xml('xl/workbook.xml').findall('{*}sheets/{*}sheet')
        if len(tabs) > 25:
            raise ValueError("Too many tabs")
        refs = {r.get('Id'): r.get('Target','') for r in xml('xl/_rels/workbook.xml.rels')}
        shared = [strings(s) for s in xml('xl/sharedStrings.xml')] if 'xl/sharedStrings.xml' in book.namelist() else []
        result = {}
        for tab in tabs:
            name = tab.get('name','').strip().upper()
            if name not in ('TRANSPORT','TOURIST ATTRACTION FEES-TICKETS','PHUKET KRABI SAMUI','PATTAYA BANGKOK','RATES','3.ROAD','5. SIGHTSEEING','6.SIC TOURS','CT-YK'):
                continue
            ref = next(v for k,v in tab.attrib.items() if k.endswith('}id'))
            path = refs[ref].removeprefix('/xl/')
            if not re.fullmatch(r'worksheets/sheet\d+\.xml',path):
                raise ValueError("Invalid tab")
            rows = {}
            for row in xml('xl/'+path).findall('{*}sheetData/{*}row'):
                idx = int(row.get('r'))
                values = ['']*18
                for c in row.findall('{*}c'):
                    m = re.fullmatch(r'([A-R])\d+', c.get('r',''))
                    if not m or c.get('t') in ('e','b'):
                        continue
                    txt = c.findtext('{*}v') or ''
                    if c.get('t')=='s':
                        txt = shared[int(txt)]
                    if c.get('t')=='inlineStr':
                        txt = strings(c)
                    values[ord(m[1])-65] = ' '.join(txt.split())[:600]
                if any(values):
                    rows[idx] = values
            result[name] = rows
        return result

KINDS = ('Airport','Inter-hotel','Disposal','Transfer','Activity','Meal','Hotel','Flight','Guide','Other')
BASES = ('Vehicle','Person','Room/night','Unit')
CURRENCY = ('IDR','THB','INR','USD','EUR','AED','VND','HKD','LKR','MOP','AZN')


def rate_id(*parts):
    return sha256('|'.join(str(x).lower().strip() for x in parts).encode()).hexdigest()[:24]


def price(val):
    value = str(val).strip()
    if not re.fullmatch(r'\d{1,10}(?:\.\d{1,4})?', value):
        return ''
    return str(Decimal(value).quantize(Decimal('0.0001'))).rstrip('0').rstrip('.')


def parse_rates(raw, supplier):
    result, skipped = [], []
    tabs = read_workbook(raw)
    if 'CT-YK' in tabs:
        return phuket_rates(tabs['CT-YK'],supplier)
    if any(t in tabs for t in ('3.ROAD','5. SIGHTSEEING','6.SIC TOURS')):
        result,skipped=tsa_rates(tabs,supplier)
        if result and len(result)<=1200:return {'rates':result,'skipped':skipped}
        raise ValueError('No unambiguous TSA rates found')
    for tab, rows in tabs.items():
        dest = {'TRANSPORT':BALI,'TOURIST ATTRACTION FEES-TICKETS':BALI,
                'PATTAYA BANGKOK':BKK,'PHUKET KRABI SAMUI':HKT}.get(tab)
        city = ''
        for n, row in sorted(rows.items()):
            a,b,c = row[:3]
            source = f'{tab} · {n}'
            before = len(result)

            def add(name, kind, basis, rate, child='', *, fleet=None, note='', slot='', infant='', cur='', minimum=1):
                if not name or (price(rate)=='' and not fleet):
                    return
                identity = rate_id(supplier, dest, source, name, kind, basis)
                result.append(dict(id=identity, supplier=supplier, region=dest, city=city,
                                   name=name[:300], category=kind, basis=basis, rate=price(rate),
                                   child=price(child), infant=price(infant), fleet=fleet or [],
                                   currency=cur or ('IDR' if dest==BALI else 'THB'), start='', end='',
                                   approved=False, source=source, note=note[:500], slot=slot,
                                   minimum=minimum))

            def vehicle(name, kind, amounts, types, note='', slot=''):
                fleet = [dict(name=label, capacity=cap, rate=price(p))
                         for (label,cap),p in zip(types,amounts) if price(p)!='']
                add(name,kind,'Vehicle','',fleet=fleet,note=note,slot=slot)

            if tab=='RATES':
                if n==1:
                    continue
                dest,city,name,kind,basis,cur,unit,ch,inf,capacity,note = row[:11]
                if kind=='Hotel':
                    # Dated hotel contracts use text ISO dates; never guess Excel serials or dates.
                    start,end,ref,book_start,book_end,max_rooms,market=row[11:18]
                    try:
                        valid=(date.fromisoformat(start).isoformat()==start and
                               date.fromisoformat(end).isoformat()==end and start<=end and
                               bool(ref) and basis=='Room/night' and
                               ((not book_start and not book_end) or
                                (date.fromisoformat(book_start).isoformat()==book_start and
                                 date.fromisoformat(book_end).isoformat()==book_end and book_start<=book_end)) and
                               max_rooms.isdigit() and 1<=int(max_rooms)<=500 and bool(market))
                    except ValueError:
                        valid=False
                    if not valid:
                        skipped.append('Rates · '+str(n)+' · Hotel requires valid stay dates, source, room limit and market.')
                        continue
                if dest in REGIONS and kind in KINDS and basis in BASES and cur in CURRENCY:
                    if basis=='Vehicle' and capacity.isdigit() and 0<int(capacity)<=100:
                        vehicle(name,kind,[unit],[('Private',int(capacity))],note)
                        if len(result)>before:
                            result[-1]['currency']=cur
                    elif basis!='Vehicle':
                        add(name,kind,basis,unit,ch,infant=inf,cur=cur,note=note)
                        if kind=='Hotel' and len(result)>before:
                            item=result[-1]
                            item.update(start=start,end=end,source='Hotel contract · '+ref[:180],
                                        bookingStart=book_start,bookingEnd=book_end,
                                        maxRooms=int(max_rooms),market=market[:100])
                            item['id']=rate_id(supplier,dest,city,name,kind,basis,start,end,book_start,book_end,ref,unit)
            elif tab=='TRANSPORT':
                if not b or not c or n<11 or n>20:
                    continue
                city='Bali'
                label=b.replace('Airport - Hotel','DPS airport ↔ Hotel').replace('FULLDAY','Full day').replace('HALFDAY','Half day')
                if 'overnight' in b.lower():
                    add(label,'Other','Unit',c)
                else:
                    kind='Airport' if 'airport' in b.lower() else 'Disposal'
                    slot = ('kuta' if 'Kuta' in b else 'ubud' if 'Ubud' in b else
                            'full' if b.startswith('FULLDAY (') else '')
                    vehicle(label,kind,row[2:5],[('Avanza',4),('Innova',5),('Hi Ace',12)],
                            'Verify disposal hours, route and luggage. Workbook currency and validity need confirmation.',slot)
                    add('Luggage van · '+label,'Transfer','Unit',row[5])
            elif tab=='TOURIST ATTRACTION FEES-TICKETS':
                if n<5 or n>97 or not a or a.startswith('NOTE'):
                    continue
                if not b and 'FREE ENTRANCE' not in a:
                    if not a.startswith('PIRATES'):
                        city=a.title()
                    continue
                slot=next((slot for prefix,slot in [('KINTAMANI (','view'),('TEGALALANG','rice'),
                          ('THE REAL BALI','swing'),('ULUNDANU','lake'),('HANDARA','gate'),('TANAH LOT','tanah'),
                          ('COMBO 1','water'),('ULUWATU TEMPLE','temple'),('KECAK DANCE AT ULUWATU','dance')]
                           if a.startswith(prefix)),'')
                free = 'FREE ENTRANCE' in a
                note = 'Child 3–11 only with 2+ adults. '+row[3]
                if a.startswith('ELEPHANT CAVE'):
                    note += ' Conflicting duplicate. Verify price individually.'
                add(a,'Activity','Person','0' if free else b,'0' if free else c,slot=slot,note=note)
            elif dest==BKK:
                if n<10 or not a:
                    continue
                city='Pattaya' if n<=17 or 36<=n<=57 or 77<=n<=80 else 'Bangkok'
                fleet=[('Car',3),('Innova',4),('Van',10)]
                if 10<=n<=26 and price(row[3]):
                    name=a.replace('SUV AIRPORT','BKK Airport').replace('BKK HOTEL','Bangkok Hotel')
                    kind=('Airport' if 'AIRPORT' in a else 'Inter-hotel' if n in (16,19) else 'Transfer')
                    slot={10:'arrive',16:'change',22:'depart',23:'city',24:'safariCar',26:'cruiseCar'}.get(n,'')
                    vehicle(name,kind,row[3:6],fleet,b,slot)
                    if n==23:
                        fee=re.search(r'(\d+)\s*THB PER PERSON',b)
                        if fee:
                            add('Golden & Marble Temple tickets','Activity','Person',fee[1],slot='temples')
                elif n in (73,74):
                    vehicle('Coach per day · '+b,'Transfer',[c.split()[0]],[(b,int(b.split()[0]))])
                elif (36<=n<=57 or 61<=n<=71 or 77<=n<=82) and c:
                    fee=re.match(r'(\d+)\s+PER PERSON',c)
                    if fee:
                        note=c.split('PER PERSON')[-1].strip()
                        name=a+(' '+note if note else '')
                        slot={36:'coral',38:'alcazar',61:'safari',64:'cruise'}.get(n,'')
                        add(name,'Meal' if n>=77 else 'Activity','Person',fee[1],slot=slot,
                            note='Check SIC and pickup inclusions. Child charges unconfirmed.')
                    else:
                        skipped.append(source+' · split ticket options manually')
                    if b and n not in (61,64):
                        amounts=re.findall(r'\d+',b)
                        if len(amounts)==3:
                            vehicle(a+' · return transfer','Transfer',amounts,fleet,'Check vehicle rates against transport tab.')
                        elif len(amounts)==1:
                            add(a+' · private pickup and drop','Transfer','Unit',amounts[0],
                                note='Per pickup/drop. Verify capacity.',slot='alcazarCar' if n==38 else '')
                else:
                    continue
            elif dest==HKT:
                if not a or n<4 or 85<=n<101 or n>=144 or a.lower().startswith('remark') or n in (69,101,124,131,140):
                    continue
                city='Krabi' if 69<n<85 or n>131 else 'Phuket'
                # Do not infer capacities from unrelated routes. Require admin selection.
                fleet=[('Car',0),('Van',0)]
                if n>=102:
                    kind='Airport' if 'airport' in a.lower() else 'Inter-hotel' if n==110 or 125<=n<=130 or n>=141 else 'Transfer'
                    vehicle(city+' · '+a,kind,[c,b],fleet,'Expired transfer block. Confirm capacity, direction and any night supplement.',
                            {102:'hkt',110:'cross',132:'kbv'}.get(n,''))
                else:
                    for idx,boat in [(1,'Big boat'),(3,'Speedboat'),(5,'Longtail'),(7,'')]:
                        slot = 'phi' if n==5 and idx==3 else 'four' if n==72 and idx==5 else ''
                        label = a+(' · '+boat if boat and 'ferry' not in a.lower() else '')
                        add(label,'Activity','Person',row[idx],row[idx+1],slot=slot,
                            note='Check park fees, pier transfers, pickup zone and child eligibility.',
                            minimum=4 if 'minimum 4 pax' in a.lower() else 1)
                    if price(row[9]) or price(row[10]):
                        vehicle(a+' · private transport','Transfer',[row[10],row[9]],fleet,'Check whether already included.')
            if before==len(result):
                skipped.append(source+' · no unambiguous numeric rate')
    if not result or len(result)>1200:
        raise ValueError('Unsupported or empty sheet')
    return {'rates':result,'skipped':skipped}

 
def phuket_rates(rows, supplier):
    """CT-YK: rates remain in the private catalogue, not in application code."""
    result, skipped = [], []
    # Section-specific columns; the same Sedan / SUV / Van policy throughout.
    road = set(range(14,64)) | set(range(67,81)) | {87,89,90,91,92,93,94,138,226,228,229,230,361,368,369}
    vehicle_cd = {106,109,111,119,123,170,183,185,186,190,192,205,206,253,257,260,268,269,270,281,282,316,332,341,350,358,380,381}
    vehicle_ce = {221,222,249,303,310,361,368,369}
    vehicle_de = {211,212,213,214,240,241,242,299,326}
    person_ce = {217,219,220,*range(233,240),*range(244,249),302,309,371}
    person_cd = {*range(99,106),107,108,110,112,114,117,118,121,122,*range(141,154),155,
                 *range(159,170),*range(172,178),*range(180,183),187,188,189,191,194,195,196,197,
                 *range(199,205),207,208,252,255,256,259,*range(262,268),*range(272,281),
                 *range(312,316),318,319,320,323,324,325,330,337,338,*range(344,350),
                 *range(352,358),372,373,374}
    prefixes = {119:'Krabi kayak',123:'Krabi elephant sanctuary',138:'Krabi ATV',170:'James Bond / Phi Phi option',
                190:'Coral Island',192:'Three Islands from Phuket',205:'Similan',206:'Similan',
                244:'Carnival Magic',245:'Carnival Magic',246:'Carnival Magic',247:'Carnival Magic',248:'Carnival Magic',
                252:'Dino Park',255:'Bangla Boxing',256:'Bangla Boxing',259:'Baan Teelanka',
                262:'Siam Niramit',263:'Siam Niramit',264:'Siam Niramit',265:'Siam Niramit',266:'Siam Niramit',267:'Siam Niramit',
                278:'Tiger Kingdom',279:'Tiger Kingdom',280:'Tiger Kingdom',310:'Bird Park',
                330:'Andamanda Water Park',341:'Phuket Paradise',358:'Elephant sanctuary'}
    for n,row in sorted(rows.items()):
        a,b,c,d,e,f = row[:6]
        if not a or n<14 or n>381: continue
        city = 'Krabi' if 67<=n<=139 or n in (227,228,229,230,380) else 'Koh Samui' if 368<=n<=379 else 'Phuket'
        source = f'CT-YK · {n}'
        name = (prefixes.get(n,'')+' '+a).strip()
        name = name.replace('Patong Beach','Patong Hotel').replace('Karon , Kata Beach','Karon / Kata Hotel')
        name = name.replace('Citt Tour','City Tour').replace('Kimgdom','Kingdom')
        slot = {15:'hkt',45:'cross',67:'kbv',99:'four',165:'phi'}.get(n,f'hkt-{n}')
        def add(label, kind, basis, unit='', child='', fleet=None, code=slot, note=f):
            result.append(dict(id=rate_id(supplier,HKT,source,code),supplier=supplier,region=HKT,city=city,
                name=label[:300],category=kind,basis=basis,rate=unit,child=child,infant='',fleet=fleet or [],
                currency='THB',start='',end='',approved=False,source=source,note=note[:500],slot=code,minimum=1))
        def positive(v):
            p=price(v)
            return p if p and Decimal(p)>0 else ''
        if n in road or n in vehicle_cd or n in vehicle_ce or n in vehicle_de:
            first,second = (c,e) if n in vehicle_ce else (c,d) if n in vehicle_cd else (d,e)
            first,second = positive(first),positive(second)
            if n in (16,19,47,71) and first:
                fleet=[dict(name='New Fortuner',capacity=4,rate=first)]
            elif first and second:
                fleet=[dict(name=label,capacity=cap,rate=unit) for label,cap,unit in
                       [('Sedan',2,first),('SUV',4,second),('Van',8,second)]]
            else:
                skipped.append(source+' · incomplete vehicle tariff');continue
            kind = 'Airport' if 'airport' in a.lower() or n in (67,69,78) else 'Inter-hotel' if n in (45,46,47,50,54,77,80,91,93) else 'Disposal' if n in (39,40,41,42,43,89,109,211,212,213,214) else 'Transfer'
            if n==45:name='Patong Hotel to Krabi Hotel'
            if n==67:name='Krabi Airport to Ao Nang Hotel'
            if n==380:kind='Transfer'
            if n==381:kind='Transfer'
            add(name,kind,'Vehicle',fleet=fleet,note=' · '.join(x for x in (b,f, a if n==45 else '') if x))
        elif n in person_cd or n in person_ce or n in (225,227):
            unit,child=(b,c) if n in (225,227) else (c,e if n in person_ce else d)
            unit,child=positive(unit),positive(child)
            if not unit:
                skipped.append(source+' · missing adult price');continue
            # Do not assume an implausible higher child tariff.
            if n in range(233,240) and child and Decimal(child)>Decimal(unit):child=''
            kind='Meal' if n in (110,225,227) else 'Transfer' if n in {*range(141,154),155,219,220,267,371,372,373,374} else 'Activity'
            fee=re.search(r'(?:National Park|NP)\s*(\d+)\s*/\s*(\d+)',f,re.I)
            if fee:
                add(name+' · park fee excluded',kind,'Person',unit,child)
                add(name+' · National park fee','Activity','Person',fee[1],fee[2],code=f'hkt-npf-{n}',note='Separate national park fee from supplier sheet.')
            else:
                add(name,kind,'Person',unit,child)
        elif n in (304,305,306,307) and positive(c):
            add('Rock Swing '+name,'Other','Unit',positive(c))
        elif any(positive(x) for x in (c,d,e)) and n not in range(125,133):
            skipped.append(source+' · check product or pricing basis')
    if not result:raise ValueError('No usable CT-YK rates found')
    return {'rates':result,'skipped':skipped}


# This supplier template publishes road-distance norms and separate USD/km
# vehicle tariffs. Use actual cached numbers and passenger/luggage capacities;
# never treat kilometres as money or infer Cambodian vehicle prices.
TSA_CITIES = {
    'hanoi':'Hanoi','danang':'Da Nang','da nang':'Da Nang','hoi an':'Hoi An',
    'hcmc':'Ho Chi Minh City','saigon hcmc':'Ho Chi Minh City',
    'sapa':'Sapa','pqc':'Phu Quoc','phu quoc':'Phu Quoc','dalat':'Da Lat',
    'nhatrang':'Nha Trang','nha trang':'Nha Trang','hue':'Hue',
    'ninh binh':'Ninh Binh','halong bay':'Ha Long Bay','mekong delta':'Mekong Delta',
    'vung tau':'Vung Tau','quang binh phong nha ke bang':'Quang Binh',
    'siem reap':'Siem Reap','phnom penh':'Phnom Penh','phom penh':'Phnom Penh',
}
def tsa_city(text):
    return TSA_CITIES.get(re.sub(r'[^a-z0-9]+',' ',text.casefold()).strip(),'')

def tsa_money(value):
    if value.casefold()=='free': return '0'
    try:
        n=Decimal(value)
        if not n.is_finite() or n<0 or n>Decimal('1000000000'):return ''
        return price(format(n.quantize(Decimal('.0001'),rounding=ROUND_HALF_UP),'f'))
    except (InvalidOperation,ValueError):
        return ''

def tsa_rates(tabs,supplier):
    result,skipped,seen=[],[],{}
    def add(tab,row,city,name,category,basis,unit='',fleet=None,note='',slot='',child='',infant=''):
        if not city or (unit=='' and not fleet):return
        region='Cambodia' if city in ('Siem Reap','Phnom Penh') else 'Vietnam'
        source=f'{tab} · {row}'
        name=name[:300]
        key=(region,city,name.casefold(),category,basis)
        item=dict(id=rate_id(supplier,region,source,name,category,basis),supplier=supplier,
            region=region,city=city,name=name,category=category,basis=basis,currency='USD',
            rate=unit,child=child,infant=infant,fleet=fleet or [],start='',end='',
            approved=False,source=source,note=note[:500],slot=slot,minimum=1)
        old=seen.get(key)
        if old:
            if (old['rate'],old['fleet'],old['child'],old['infant'])==(unit,item['fleet'],child,infant):return
            old['note']=(old['note'][:450]+' Conflicting duplicate.').strip()
            item['note']=(item['note'][:450]+' Conflicting duplicate.').strip()
        else:seen[key]=item
        result.append(item)
    road=tabs.get('3.ROAD',{})
    fleet=[]
    vehicle_header=next((i for i,r in road.items() if 'PRICE/KM (USD)' in r[4].upper() and 'VEHICLE SIZE' in r[1].upper()),None)
    if vehicle_header:
        for i,r in sorted(road.items()):
            if i<=vehicle_header or not r[0].isdigit():continue
            seats=re.search(r'(\d+)\s*pax max',r[5],re.I)
            unit=tsa_money(r[4])
            # Standard fleet only; avoid silently selecting premium/electric or
            # same-driver supplements. Keep one published tariff per capacity.
            if not seats or not unit or 'VIP' in r[1].upper() or re.search(r'electric|same driver',r[2],re.I):continue
            cap=int(seats[1])
            if not any(v['capacity']==cap for v in fleet):
                fleet.append(dict(name=r[1][:60],capacity=cap,rate=unit))
    fleet.sort(key=lambda v:v['capacity'])
    road_note='Road norm × USD/km; one checked bag per pax. VAT, driver meals/accommodation, peak and other supplements excluded; confirm when applicable.'
    if fleet:
        paired={}
        for i,r in sorted(road.items()):
            if i>=vehicle_header:break
            city=tsa_city(r[1]);label=r[2]; km=tsa_money(r[4])
            if not city or city in ('Siem Reap','Phnom Penh') or not label or not km or not Decimal(km)>0:continue
            low=label.casefold();remarks=r[5].casefold()
            if 'surcharge' in low:continue
            if 'airport' in low and ('4-7 seater' in remarks or 'all bus-size' in remarks) and not re.search(r'city tour|lunch|dinner|\+',low):
                # Pair only the same city/zone; Phu Quoc rows describe different zones.
                if city=='Phu Quoc':
                    skipped.append(f'3.ROAD · {i} · separate airport zones need manual pricing');continue
                pair=paired.setdefault(city,{})
                pair['small' if '4-7 seater' in remarks else 'bus']=(i,Decimal(km),label)
                continue
            if re.search(r'airport|train station|air/train',low):category='Airport' if 'airport' in low else 'Transfer'
            elif re.search(r'full day|half day|disposal|city tour',low) or r[3] in ('FD','HD'):category='Disposal'
            else:category='Transfer'
            vehicles=[{**v,'rate':tsa_money(str(Decimal(v['rate'])*Decimal(km)))} for v in fleet]
            add('3.ROAD',i,city,city+' · '+label,category,'Vehicle',fleet=vehicles,
                note=(road_note+' '+r[5])[:500])
        for city,pair in paired.items():
            if 'small' not in pair or 'bus' not in pair:continue
            vehicles=[]
            for v in fleet:
                row=pair['small' if v['capacity']<=3 else 'bus']
                vehicles.append({**v,'rate':tsa_money(str(Decimal(v['rate'])*row[1]))})
            add('3.ROAD',pair['small'][0],city,city+' airport ↔ city hotel · Private transfer','Airport','Vehicle',
                fleet=vehicles,note=road_note+' Small/bus-specific distance norms; city zone only.',slot='tsa-airport')
    city=''
    for i,r in sorted(tabs.get('5. SIGHTSEEING',{}).items()):
        name=r[0]
        if not name:continue
        if not r[1] and not r[5]:
            city=tsa_city(name) or ('' if name.isupper() else city)
            continue
        unit=tsa_money(r[5])
        if not city or unit=='' or re.search(r'closed|stop sales|per (?:car|boat|vehicle|hour|group|room|canoe)|weekday|weekend|week day|holiday|weight|\baged?\b',name,re.I):
            if unit:skipped.append(f'5. SIGHTSEEING · {i} · special condition or unit; verify manually')
            continue
        # There are two height/age bands; the CRM cannot assume one child fare.
        notes='Adult ticket. Child/infant use the supplier age/height bands; enter confirmed child/infant prices if needed. '+r[8]
        add('5. SIGHTSEEING',i,city,name,'Activity','Person',unit=unit,note=notes)
    city=''
    for i,r in sorted(tabs.get('6.SIC TOURS',{}).items()):
        if 'phu quoc island' in r[0].casefold():city='Phu Quoc'
        if not r[0].isdigit():continue
        city=tsa_city(r[1]) or (city if not r[1] else '')
        name=r[2];unit=tsa_money(r[8])
        if not name or not city or unit=='' or re.search(r'\d+[-–]days?|closed|stop sales',name,re.I):
            if name:skipped.append(f'6.SIC TOURS · {i} · route or conditions need manual pricing')
            continue
        add('6.SIC TOURS',i,city,'SIC · '+name,'Activity','Person',unit=unit,
            note=('Shared tour; child rates unconfirmed. Pickup: '+r[5]+' · '+r[4]+' · '+r[9])[:500])
    if road:
        # Read the mandatory per-person daily operations fee from the source note.
        for i,r in sorted(road.items()):
            if 'handling fee' in r[2].casefold() and 'mandatory' in r[2].casefold():
                m=re.search(r'([0-9]+(?:\.[0-9]+)?)\s*USD per person per day',r[3],re.I)
                if m:
                    fee=tsa_money(m[1])
                    add('3.ROAD',i,'Hanoi','Operations fee and daily water','Other','Person',unit=fee,
                        child=fee,infant=fee,note='Mandatory per guest per day for this supplier road package; apply quantity equal to all travel days.',slot='tsa-operations')
                break
        skipped.append('3.ROAD · Cambodia transport and special supplements require a confirmed local tariff.')
        skipped.append('3.ROAD · VAT and seasonal, single-service, mountain-road and timing supplements are excluded from base road rates; confirm and enter separately.')
    skipped.append('4.GUIDE and hotel sheets · confirm guide group band and accommodation rates separately; no automatic airport guide.')
    return result,skipped
