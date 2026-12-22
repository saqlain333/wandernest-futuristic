"""Read-only ORION/LEDGER reports from the existing private CRM store."""
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from html import escape

def amount(value):
    try:
        if value is None or value == '':
            return None
        number = Decimal(str(value))
        return number if number.is_finite() and number >= 0 else None
    except (InvalidOperation, ValueError):
        return None

def report(state, today):
    day = today.isoformat()
    month = day[:7]
    pending, follow, rates, balances, gaps = [], [], [], [], []
    totals = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
    voucher_totals = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
    for entry in state.get('jobs', []):
        job, result = entry.get('job', {}), entry.get('result', {})
        ref, agent, cur = job.get('reference', ''), job.get('agent', ''), job.get('base', '')
        status = entry.get('status')
        if status in ('Approved', 'Sent') and job.get('follow') and job['follow'] <= day:
            follow.append((ref, agent, job['follow']))
        if status != 'Confirmed':
            continue
        ops = entry.get('operations') or []
        for i, row in enumerate(result.get('rows', [])):
            op = ops[i] if i < len(ops) else {}
            if op.get('status') != 'Confirmed':
                pending.append((ref, job.get('arrival',''), row.get('name','Service'),
                                op.get('status','Not recorded')))
        sale, paid = amount(result.get('selling')), amount(entry.get('paid'))
        actual, supplier_paid = amount(entry.get('actual')), amount(entry.get('supplierPaid'))
        tax = amount(job.get('tax') or '0')
        if sale is None or paid is None or actual is None or supplier_paid is None:
            gaps.append((ref, 'Missing selling, paid, actual cost or supplier payment figure'))
        if sale is not None and paid is not None and paid > sale:
            gaps.append((ref, 'Customer payment exceeds selling amount'))
        if actual is not None and supplier_paid is not None and supplier_paid > actual:
            gaps.append((ref, 'Supplier payment exceeds actual cost'))
        if sale is not None and paid is not None and sale > paid:
            balances.append((ref, agent, cur, 'Customer receivable', sale-paid))
        if actual is not None and supplier_paid is not None and actual > supplier_paid:
            balances.append((ref, agent, cur, 'Supplier payable', actual-supplier_paid))
        confirmed = next((str(h[1])[:7] for h in entry.get('history', [])
                          if len(h)>1 and h[0]=='Confirmed'), '')
        if confirmed == month and sale is not None and actual is not None and tax is not None and cur:
            bucket = totals[(agent, cur)]
            bucket[0] += 1
            bucket[1] += sale
            bucket[2] += sale - tax - actual
        elif confirmed == month:
            gaps.append((ref, 'Excluded from monthly margin: missing actual values'))
    for row in state.get('rates', []):
        end = row.get('end')
        if not row.get('approved') or not end or end < day:
            rates.append((row.get('supplier',''),row.get('name',''),end or 'Not recorded',
                          'Unapproved' if not row.get('approved') else 'Expired or missing validity'))
    for row in state.get('voucherBook', []):
        if row.get('cancelled') or str(row.get('booked',''))[:7] != month:
            continue
        sale,cost = amount(row.get('sale')),amount(row.get('cost'))
        if sale is None or cost is None or not row.get('currency'):
            gaps.append((row.get('reference',''), 'Voucher finance incomplete'))
            continue
        bucket=voucher_totals[(row.get('company',''),row['currency'])]
        bucket[0]+=1
        bucket[1]+=sale/100
        bucket[2]+=(sale-cost)/100
    return dict(month=month,pending=pending,follow=follow,rates=rates,balances=balances,
                gaps=gaps,totals=totals,voucher_totals=voucher_totals)

def table(headers, rows):
    def cell(x):
        return escape(format(x,',.2f') if isinstance(x,Decimal) else str(x))
    body=''.join('<tr>'+''.join('<td>'+cell(x)+'</td>' for x in row)+'</tr>' for row in rows[:300])
    if not body:
        body='<tr><td colspan="'+str(len(headers))+'">No matching recorded items.</td></tr>'
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+cell(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+body+'</tbody></table></div>' + ('<p>Showing first 300 rows.</p>' if len(rows)>300 else '')

def page_html(data, role):
    def section(title, rows, headers):
        return '<section><h2>'+escape(title)+' ('+str(len(rows))+')</h2>'+table(headers,rows)+'</section>'
    if role=='orion':
        title='ORION · Operations'
        content=section('Services awaiting confirmation',data['pending'],('Reference','Arrival','Service','Status'))
        content+=section('Overdue quotation follow-ups',data['follow'],('Reference','Agent','Due date'))
        content+=section('Supplier rates requiring review',data['rates'],('Supplier','Service','Validity end','Issue'))
        content+='<p>Review each flagged item with the relevant supplier or agent. This manager does not change rates, send messages or confirm bookings.</p>'
    else:
        title='LEDGER · Finance'
        headers=('Agent','Currency','Bookings','Recorded sales','Recorded margin')
        content='<p>Month: '+escape(data['month'])+'. Figures are based on recorded amounts, not bank reconciliation. CRM margin excludes recorded tax; voucher margin is sales less purchase. The two sources are kept separate to avoid double-counting.</p>'
        content+=section('CRM confirmed bookings with actual cost',[(a,c,*v) for (a,c),v in sorted(data['totals'].items())],headers)
        content+=section('Voucher register',[(a,c,*v) for (a,c),v in sorted(data['voucher_totals'].items())],headers)
        content+=section('Outstanding recorded balances',data['balances'],('Reference','Agent','Currency','Type','Amount'))
        content+=section('Financial checks',data['gaps'],('Reference','Issue'))
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+title+'</title><style>body{margin:0;background:#f4f7f7;color:#142b30;font:15px system-ui}main{max-width:1150px;margin:auto;padding:24px}a{color:#006d77}h1{font-size:28px}h2{font-size:18px}section{background:white;border:1px solid #dce5e5;border-radius:12px;padding:18px;margin:18px 0}.scroll{overflow:auto}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:10px;border-bottom:1px solid #e6eded;white-space:nowrap}th{background:#edf4f3}p{line-height:1.6}</style></head><body><main><a href="/studio/crm">← Back to CRM</a><h1>'+title+'</h1><p>Admin-only · Read-only report · Reload to refresh the saved records.</p>'+content+'</main></body></html>'
