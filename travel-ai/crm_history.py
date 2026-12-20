"""Retrieve itinerary patterns, never raw private voucher content or commercial data."""
import json
import re
from datetime import date
from pathlib import Path
from functools import lru_cache
from crm_rates import THAI_REGIONS

CITIES = {
    'Bali': 'Kuta|Ubud|Seminyak|Nusa Dua|Sanur|Canggu|Uluwatu|Jimbaran|Nusa Penida|Legian',
    'Thailand': 'Bangkok|Pattaya|Phuket|Krabi|Koh Samui|Chiang Mai|Chiang Rai|Hua Hin|Khao Lak|Koh Phi Phi|Koh Lanta|Koh Tao',
    'Vietnam': 'Da Nang|Hanoi|Hoi An|Phu Quoc|Ho Chi Minh City|Sapa|Ha Long Bay|Ninh Binh|Hue|Nha Trang|Da Lat|Can Tho',
    'Cambodia': 'Siem Reap|Phnom Penh',
}
# Controlled vocabulary: even free-form voucher notes cannot be forwarded.
SERVICES = {
    'Bali': 'Kintamani|Mount Batur|Tegalalang|Coffee plantation|Pioneer Swing|Real Bali Swing|Aloha Swing|Tegenungan|West Nusa Penida|East Nusa Penida|Nusa Penida|Kelingking|Broken Beach|Angel Billabong|Crystal Bay|Banana boat|Jet ski|Flying fish|Parasailing|Uluwatu Temple|Kecak|ATV|Fun Adventure|Tarantula|White water rafting|Ulun Danu|Handara Gate|Tanah Lot|Monkey Forest|Tirta Empul|Ubud Palace|Bali Safari|Bali Zoo|Bali Bird Park|Lempuyang|Lovina|Sunrise jeep',
    'Thailand': 'Coral Island|Alcazar|Nong Nooch|Safari World|Marine Park|Floating Market|Bangkok city tour|Golden Buddha|Wat Pho|Wat Arun|Chao Phraya|Phi Phi|Four Islands|Seven Islands|James Bond Island|Hot Spring|Emerald Pool|Tiger Kingdom|Medium Tiger|Rock Beach Swing|Siam Niramit|Rafting|Phuket city tour|Wat Chalong|Old Town|Karon Viewpoint|Underwater World|Sanctuary of Truth|Art in Paradise|Dream World|Mahanakhon|Elephant sanctuary',
    'Vietnam': 'Ba Na Hills|Golden Bridge|Cable car|Fantasy Park|French Village|Marble Mountains|Hoi An|Basket boat|Lantern boat|Ha Long Bay|Sung Sot|Luon Cave|Titop|Ninh Binh|Trang An|Tam Coc|Hoa Lu|Mua Cave|Cu Chi Tunnels|Mekong Delta|VinWonders|Grand World|Hon Thom|Sun World|Fansipan|Water puppet|Hanoi city tour|Da Nang city tour|Dragon Bridge|Coconut village|Linh Ung|Son Tra',
    'Cambodia': 'Angkor Wat|Angkor Thom|Bayon|Ta Prohm|Tonle Sap|Phnom Penh city tour|Royal Palace|Silver Pagoda|Kulen Mountain',
}
ALIASES = {'Noong Nooch':'Nong Nooch','Tegallalang':'Tegalalang','Ulundanu':'Ulun Danu',
           '07 island':'Seven Islands','7 island':'Seven Islands','04 island':'Four Islands',
           '4 island':'Four Islands','Halong Bay':'Ha Long Bay','Bana Hills':'Ba Na Hills',
           'Coral SIC':'Coral Island'}
COMMON = 'Airport transfer|Airport pickup|Airport drop|Inter-hotel transfer|Intercity transfer|Private|Shared|PVT|SIC|Speedboat|Lunch|Dinner|Leisure|National park fees|NPF|Guide|Disposal'
def normalize(value):
    return re.sub(r'[^a-z0-9]+',' ',str(value).lower()).strip()

def matches(text, labels):
    clean = ' '+normalize(text)+' '
    return [label for label in labels.split('|') if ' '+normalize(label)+' ' in clean]

def services(region, text):
    found=matches(text,SERVICES[region])
    for alias,label in ALIASES.items():
        if label in SERVICES[region].split('|') and matches(text,alias) and label not in found:
            found.append(label)
    return found

def route_from_hotels(row, region, arrival, departure):
    lookup={normalize(c):c for c in CITIES[region].split('|')}
    route=[]
    try:
        for h in row.get('hotels',[]):
            city=lookup.get(normalize(h[5]))
            start,end=date.fromisoformat(h[1]),date.fromisoformat(h[2])
            if not city or not arrival<=start<end<=departure:
                return []
            route.append((start,end,city))
        route.sort()
        if not route or route[0][0]!=arrival or route[-1][1]!=departure or any(a[1]!=b[0] for a,b in zip(route,route[1:])):
            return []
        return [[city,(end-start).days] for start,end,city in route]
    except (ValueError,IndexError,TypeError):
        return []

def private_template(row, region):
    if row.get('cancelled'):
        return None
    f=row.get('fields',{})
    destination=f.get('destination','')
    city_tags=matches(destination,CITIES[region])
    # Reject mixed/other destination vouchers; hotel route can establish country too.
    if any(matches(destination,other+'|'+CITIES[other]) for other in CITIES if other!=region):
        return None
    try:
        arrival,departure=date.fromisoformat(f['arrival']),date.fromisoformat(f['departure'])
        n=(departure-arrival).days
    except (KeyError,ValueError,TypeError):
        return None
    if not 1<=n<=90:
        return None
    route=route_from_hotels(row,region,arrival,departure)
    if not (route or city_tags or matches(destination,region)):
        return None
    city_tags=list(dict.fromkeys(city_tags+matches(f.get('itinerary',''),CITIES[region])))
    days={}
    day=0
    for line in f.get('itinerary','').splitlines():
        heading=re.match(r'^\s*Day\s*(\d+)\b\s*[.\-:–—)]?\s*(.*)$',line,re.I)
        if heading:
            day=int(heading[1]);line=heading[2]
        if not 1<=day<=n+1:
            continue
        # Extract only named activities; omit negative/unconfirmed text.
        for part in re.split(r';|\n',line):
            if re.search(r'\b(?:no|not|without|excluded|optional|confirm|cancelled)\b',part,re.I):
                continue
            found=services(region,part)
            if found:
                tags=matches(part,COMMON)
                days.setdefault(day,[]).extend(found+tags)
    if not days:
        return None
    return {'source':'saved voucher','route':route,'cities':city_tags,'nights':n,
            'days':[[d,list(dict.fromkeys(labels))] for d,labels in sorted(days.items())]}

@lru_cache(maxsize=1)
def curated():
    root=Path(__file__).resolve().parent.parent/'prototype/data'
    records=[]
    for p in json.loads((root/'voucher-packages.json').read_text())['packages']:
        if p.get('country') in CITIES:
            records.append((p['country'],{'source':'reference itinerary','route':p['route'],
                'days':[[i+1,d] for i,d in enumerate(p['days'])]}))
    for p in json.loads((root/'packages-thailand.json').read_text())['packages']:
        records.append(('Thailand',{'source':'reference itinerary','route':p['route'],
            'days':[[i+1,[d]] for i,d in enumerate(p['dayAllocation'])]}))
    return records

def context(state,region,enquiry):
    requested=matches(enquiry,CITIES[region])
    requested_order=sorted(requested,key=lambda c:normalize(enquiry).find(normalize(c)))
    requested_services=services(region,enquiry)
    # Match explicit durations on either side of a city, allowing shorthand.
    query=normalize(enquiry)
    nights={}
    for c in requested:
        m=re.search(r'\b(\d+)\s*(?:n|nights?|nts?)?\s*'+normalize(c)+r'\b',query) or re.search(r'\b'+normalize(c)+r'\s+(\d+)\s*(?:n|nights?|nts?)?\b',query)
        if m:nights[c]=int(m[1])
    candidates=[r for dest,r in curated() if dest==region]
    candidates.extend(p for row in state.get('voucherBook',[]) if (p:=private_template(row,region)))
    def score(r):
        cities=[c for c,_ in r['route']] or r.get('cities',[])
        overlap=len(set(cities)&set(requested))
        exact=bool(requested_order and cities==requested_order)
        duration=sum(nights.get(c)==n for c,n in r['route'])
        labels=services(region,json.dumps(r['days']))
        return 12*overlap+15*exact+4*duration+2*len(set(labels)&set(requested_services))+(r['source']=='saved voucher')-len(set(cities)-set(requested))
    chosen=[];seen=set()
    for r in sorted(candidates,key=score,reverse=True):
        known=[c for c,_ in r['route']] or r.get('cities',[])
        if requested and known and not set(requested)&set(known):
            continue
        fingerprint=json.dumps([r['route'],r['days']],sort_keys=True)
        if fingerprint in seen:continue
        seen.add(fingerprint);chosen.append(r)
        if len(chosen)==5:break
    # Only canonical service labels from tariff names, never raw tariff text.
    rate_hints=set()
    for r in state.get('rates',[]):
        if r.get('region')==region or region=='Thailand' and r.get('region') in THAI_REGIONS:
            rate_hints.update(services(region,r.get('name','')))
    return chosen,sorted(rate_hints),{'savedVouchers':sum(r['source']=='saved voucher' for r in chosen),
        'referenceItineraries':sum(r['source']=='reference itinerary' for r in chosen)}
