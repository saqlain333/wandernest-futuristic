"""Admin-only performance reporting; attribution comes from verified sessions."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from collections import defaultdict
import csv
import io

ZONE = timezone(timedelta(hours=5, minutes=30))

def account_actor(user):
    return [user.get('reportId') or user['id'], user['username']]

def record_activity(entry, actor, action, now):
    entry.setdefault('staffEvents', []).append([action, now.isoformat(), *actor])

def report_range(start, end, today):
    start = date.fromisoformat(start) if start else today.replace(day=1)
    end = date.fromisoformat(end) if end else today
    if end < start:
        raise ValueError('End date must not precede start date.')
    return start.isoformat(), end.isoformat()

def build_report(state, users, start, end, audit=()):
    rows = {}
    activity = []
    def row(key, name):
        return rows.setdefault(key, dict(id=key, name=name, active=None, enquiries=0,
            costings=0, quotations=0, sent=0, confirmed=0, followUps=0, openFollowUps=0,
            operations=0, vouchers=0, cancelled=0, lastActivity='', lastLogin='', money={}))
    def stamp(actor, when, action, reference):
        r = row(*actor)
        r['lastActivity'] = max(r['lastActivity'], when)
        if start <= when[:10] <= end:
            activity.append(dict(id=actor[0], name=r['name'], date=when, action=action, reference=reference))
        return r
    def cash(r, source, cur, sale, cost, profit):
        key=source+' · '+cur
        m=r['money'].setdefault(key,dict(source=source,currency=cur,sales=Decimal(0),cost=Decimal(0),profit=Decimal(0)))
        for k,v in [('sales',sale),('cost',cost),('profit',profit)]:
            m[k]+=Decimal(v)
    for u in users:
        r=row(*account_actor(u))
        r.update(name=u.get('assigned_to') or u['username'],active=u['active'])
        for e in audit:
            if e['action']=='Signed in' and e['actor']=='staff-'+u['id'][:8]:
                r['lastLogin']=datetime.fromisoformat(e['time']).astimezone(ZONE).isoformat()
                break
    metrics={'Created':'enquiries','Costing':'costings','Approved':'quotations','Sent':'sent',
             'Confirmed':'confirmed','Follow-up':'followUps','Operations':'operations','Cancelled':'cancelled'}
    for e in state.get('jobs',[]):
        job=e['job']
        ref=job.get('reference','')
        events=e.get('staffEvents',[])
        # Historical stages cannot be attributed to someone who later edits the case.
        if not any(x[0]=='Created' for x in events):
            hist=e.get('history',[])
            if hist:
                events=[['Created',hist[0][1],'unassigned','Historical / unassigned']]+events
            for stage in ('Costing','Approved','Sent','Confirmed','Cancelled'):
                first=next((h[1] for h in hist if h[0]==stage),None)
                if first and not any(x[0]==stage and x[1]==first for x in events):
                    events=events+[[stage,first,'unassigned','Historical / unassigned']]
        seen=set()
        owner=None
        confirmer=None
        for action, when, key, name in sorted(events,key=lambda x:x[1]):
            r=stamp([key,name],when,action,ref)
            if action=='Created' or action=='Follow-up':
                owner=r
            if action=='Confirmed' and confirmer is None:
                confirmer=(r,when)
            metric=metrics.get(action)
            if metric and start<=when[:10]<=end and (key,metric) not in seen:
                r[metric]+=1
                seen.add((key,metric))
        if owner and e['status'] in ('Approved','Sent') and start<=job.get('follow','')<=end:
            owner['openFollowUps']+=1
        if confirmer and e['status']=='Confirmed' and start<=confirmer[1][:10]<=end:
            result=e['result']
            sale=Decimal(result['selling'])
            cost=Decimal(e.get('actual') or result['subtotal'])
            cash(confirmer[0],'CRM',job['base'],sale,cost,sale-cost-Decimal(job.get('tax') or '0'))
    for v in state.get('voucherBook',[]):
        actor=v.get('reportOwner') or ['legacy:'+v.get('actor','Unknown'),'Historical · '+v.get('actor','Unknown')]
        r=stamp(actor,v['created'],'Voucher saved',v.get('reference',''))
        if not v.get('cancelled') and start<=v['booked']<=end:
            r['vouchers']+=1
            sale,cost=Decimal(v['sale'])/100,Decimal(v['cost'])/100
            cash(r,'Voucher register',v['currency'],sale,cost,sale-cost)
    for r in rows.values():
        r['money']=[{**m,**{k:str(m[k]) for k in ('sales','cost','profit')}} for m in r['money'].values()]
    return dict(start=start,end=end,rows=sorted(rows.values(),key=lambda r:r['name'].casefold()),
                activity=sorted(activity,key=lambda a:a['date'],reverse=True)[:500])

def export_report(report, selected=''):
    out=io.StringIO()
    w=csv.writer(out)
    def safe(value):
        return "'"+value if isinstance(value,str) and value.startswith(('=','+','-','@','\t','\r')) else value
    w.writerow(['From',report['start'],'To',report['end']])
    w.writerow(['Staff','Enquiries','Costings','Quotations','Sent','Confirmed','Follow-ups','Open follow-ups','Operations','Vouchers','Cancelled','Last activity','Last login (recent)'])
    for r in report['rows']:
        if not selected or r['id']==selected:
            w.writerow([safe(r[k]) for k in ('name','enquiries','costings','quotations','sent','confirmed','followUps','openFollowUps','operations','vouchers','cancelled','lastActivity','lastLogin')])
    w.writerow([])
    w.writerow(['Staff','Source','Currency','Sales','Purchase','Profit'])
    for r in report['rows']:
        if not selected or r['id']==selected:
            for m in r['money']:
                w.writerow([safe(r['name']),m['source'],m['currency'],m['sales'],m['cost'],m['profit']])
    w.writerow([])
    w.writerow(['Staff','Time','Action','Reference'])
    for e in report['activity']:
        if not selected or e['id']==selected:
            w.writerow([safe(e[k]) for k in ('name','date','action','reference')])
    return '\ufeff'+out.getvalue()
