"""Read values only, from the supported supplier workbooks. No external links or macros."""
import io
import re
import zipfile
from decimal import Decimal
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
            if name not in ('TRANSPORT','TOURIST ATTRACTION FEES-TICKETS','PHUKET KRABI SAMUI','PATTAYA BANGKOK','RATES'):
                continue
            ref = next(v for k,v in tab.attrib.items() if k.endswith('}id'))
            path = refs[ref].removeprefix('/xl/')
            if not re.fullmatch(r'worksheets/sheet\d+\.xml',path):
                raise ValueError("Invalid tab")
            rows = {}
            for row in xml('xl/'+path).findall('{*}sheetData/{*}row'):
                idx = int(row.get('r'))
                values = ['']*14
                for c in row.findall('{*}c'):
                    m = re.fullmatch(r'([A-N])\d+', c.get('r',''))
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
                if dest in REGIONS and kind in KINDS and basis in BASES and cur in CURRENCY:
                    if basis=='Vehicle' and capacity.isdigit() and 0<int(capacity)<=100:
                        vehicle(name,kind,[unit],[('Private',int(capacity))],note)
                        if len(result)>before:
                            result[-1]['currency']=cur
                    elif basis!='Vehicle':
                        add(name,kind,basis,unit,ch,infant=inf,cur=cur,note=note)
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

