"""Admin-approved reusable itinerary preferences; never modify supplier tariffs."""
import re
from crm_pricing import uid

REGIONS=('All destinations','Bali','Thailand','Vietnam','Cambodia')
LIMIT=40

def save_rule(state, body, now):
    rules=state.setdefault('learningRules',[])
    region=body.get('region')
    instruction=body.get('instruction')
    enabled=body.get('enabled')
    if region not in REGIONS or not isinstance(instruction,str) or type(enabled) is not bool:
        raise ValueError('Invalid correction')
    instruction=' '.join(instruction.split())
    if not 10<=len(instruction)<=400:
        raise ValueError('Correction must be 10–400 characters')
    # Pricing numbers, emails, contact numbers and credential-like content belong elsewhere.
    if re.search(r'@|https?://|\b(?:password|api.?key|token|credential|secret)\b|[₹$€£]|\b(?:INR|USD|THB|IDR|VND|KHR)\s*\d|\d\s*(?:INR|USD|THB|IDR|VND|KHR|rupees|baht|dollars?)\b|(?<!\w)\+?\d[\d ()-]{7,18}\d(?!\w)',instruction,re.I):
        raise ValueError('Keep contacts, credentials and money out of AI rules')
    key=body.get('id','')
    old=next((r for r in rules if r['id']==key),None)
    if key and not old:
        raise ValueError('Correction not found')
    if any(r is not old and r['region']==region and r['instruction'].casefold()==instruction.casefold() for r in rules):
        raise ValueError('This correction already exists')
    if not old and len(rules)>=LIMIT:
        raise ValueError('Edit or deactivate an existing rule')
    record={'id':old['id'] if old else uid(),'region':region,'instruction':instruction,
            'enabled':enabled,'updated':now.isoformat()}
    if old:
        rules[rules.index(old)]=record
    else:
        rules.insert(0,record)
    return record['id']

def preferences(state,region):
    return [r['instruction'] for r in state.get('learningRules',[])
            if r.get('enabled') is True and r.get('region') in ('All destinations',region)][:LIMIT]
