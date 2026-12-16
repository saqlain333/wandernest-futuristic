/* Pure calculation and document validation for Costing Studio. */
const Costing = (() => {
  const currencies = ['INR', 'THB', 'USD', 'VND', 'IDR', 'AED', 'HKD', 'MOP', 'AZN', 'LKR', 'EUR'];
  const categories = ['Hotel', 'Activity', 'Transfer', 'Meal', 'Other'];
  const bases = ['Fixed', 'Per adult', 'Per child', 'Per infant', 'Per traveller', 'Per room/night', 'Per vehicle'];
  const statuses = ['Draft', 'Quotation sent', 'Confirmed', 'Cancelled'];
  const number = (value, min = 0, max = 1e9) => {
    if (value === '' || value === null || value === undefined || typeof value === 'boolean') return null;
    const result = Number(value);
    return Number.isFinite(result) && result >= min && result <= max ? result : null;
  };
  const integer = (v, min = 0, max = 10000) => {
    const n = number(v, min, max);
    return n !== null && Number.isInteger(n) ? n : null;
  };
  const money = n => Math.round((n + Number.EPSILON) * 100);
  const sumPax = p => p.adults + p.children + p.infants;
  const isoDate = s => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s) &&
    Number.isFinite(Date.parse(s)) && new Date(s).toISOString().slice(0, 10) === s;
  const id = () => crypto.randomUUID();

  function newLine() {
    return {id: id(), category: 'Transfer', name: '', city: '', basis: 'Fixed', currency: 'THB',
      rate: '', qty: 1, units: 1, capacity: '', included: false, date: '', rateId: '', validFrom: '', validTo: ''};
  }
  function newDraft() {
    return {id: id(), reference: '', agent: '', destination: '', arrival: '', departure: '', status: 'Draft',
      adults: 2, children: 0, infants: 0, base: 'THB', fx: {}, markupType: 'Percent', markup: 0,
      lines: [], updated: ''};
  }
  function quantity(line, p) {
    const qty = integer(line.qty, 1);
    if (qty === null) return null;
    switch (line.basis) {
      case 'Per adult': return qty * p.adults;
      case 'Per child': return qty * p.children;
      case 'Per infant': return qty * p.infants;
      case 'Per traveller': return qty * sumPax(p);
      case 'Per room/night': {
        const nights = integer(line.units, 1, 365);
        return nights === null ? null : qty * nights;
      }
      case 'Per vehicle': {
        const capacity = integer(line.capacity, 1, 1000);
        // Quantity is number of transfers/days; capacity blank allows manually selected vehicles.
        const vehicles = line.capacity === '' ? integer(line.units, 1) : capacity === null ? null : Math.ceil(sumPax(p) / capacity);
        return vehicles === null ? null : qty * vehicles;
      }
      case 'Fixed': return qty;
      default: return null;
    }
  }
  function calculate(draft) {
    const pax = {adults: integer(draft.adults), children: integer(draft.children), infants: integer(draft.infants)};
    const paxValid = Object.values(pax).every(n => n !== null) && sumPax(pax) > 0;
    const errors = [];
    if (!paxValid) errors.push('Enter a valid traveller count.');
    if (!currencies.includes(draft.base)) errors.push('Select a costing currency.');
    if (draft.arrival && draft.departure && draft.arrival >= draft.departure) errors.push('Departure must follow arrival.');
    if (!draft.lines.length) errors.push('Add at least one cost item.');
    let subtotal = 0;
    const rows = draft.lines.map((line, i) => {
      if (!line.name.trim()) errors.push('Item ' + (i + 1) + ': enter a description.');
      if (line.included) return {amount: 0, quantity: null, included: true};
      if (line.validFrom || line.validTo) {
        const start = line.date || draft.arrival;
        let end = start;
        const nights = integer(line.units, 1, 365);
        if (line.basis === 'Per room/night' && isoDate(start) && nights !== null) {
          end = new Date(Date.parse(start) + (nights - 1) * 86400000).toISOString().slice(0, 10);
        }
        const validity = {from: line.validFrom, to: line.validTo};
        if (!validRate(validity, start) || !validRate(validity, end)) {
          errors.push('Item ' + (i + 1) + ': selected rate is outside its validity or needs a service date.');
        }
      }
      const q = paxValid ? quantity(line, pax) : null;
      const rate = number(line.rate);
      const fx = line.currency === draft.base ? 1 : number(draft.fx[line.currency], 0.00000001, 1e7);
      if (q === null || rate === null || fx === null) {
        const missing = [q === null ? 'quantity' : '', rate === null ? 'rate' : '', fx === null ? 'exchange rate for ' + line.currency : ''].filter(Boolean);
        errors.push('Item ' + (i + 1) + ': enter valid ' + missing.join(', ') + '.');
        return {amount: null, quantity: q};
      }
      const amount = money(q * rate * fx);
      if (!Number.isSafeInteger(amount) || amount > 1e13) {
        errors.push('Item ' + (i + 1) + ': amount exceeds supported range.');
        return {amount: null, quantity: q};
      }
      subtotal += amount;
      return {amount, quantity: q};
    });
    const mark = number(draft.markup, 0, draft.markupType === 'Percent' ? 10000 : 1e9);
    if (mark === null || !['Percent', 'Fixed booking', 'Fixed traveller'].includes(draft.markupType)) errors.push('Enter a valid markup.');
    const headcount = paxValid ? sumPax(pax) : 0;
    const markup = mark === null || !paxValid ? 0 : draft.markupType === 'Percent' ? Math.round(subtotal * mark / 100) :
      money(mark * (draft.markupType === 'Fixed traveller' ? headcount : 1));
    const selling = subtotal + markup;
    if (!Number.isSafeInteger(selling) || selling > 1e14) errors.push('Selling amount exceeds supported range.');
    return {rows, subtotal, markup, selling, perTraveller: headcount ? Math.round(selling / headcount) : 0,
      margin: selling ? markup / selling * 100 : 0, errors};
  }

  // Validate imported files as data only; allow only application-owned fields.
  const string = (v, max = 200) => typeof v === 'string' ? v.slice(0, max) : '';
  const choice = (v, allowed, fallback) => allowed.includes(v) ? v : fallback;
  const date = v => isoDate(v) ? v : '';
  const safeNum = (v, fallback = '') => number(v) === null ? fallback : Number(v);
  function cleanLine(v) {
    if (!v || typeof v !== 'object') throw Error('Invalid cost item.');
    return {id: string(v.id, 80) || id(), category: choice(v.category, categories, 'Other'), name: string(v.name),
      city: string(v.city, 80), basis: choice(v.basis, bases, 'Fixed'), currency: choice(v.currency, currencies, 'THB'),
      rate: safeNum(v.rate), qty: safeNum(v.qty), units: safeNum(v.units), capacity: safeNum(v.capacity),
      included: v.included === true, date: date(v.date), rateId: string(v.rateId, 80), validFrom: date(v.validFrom), validTo: date(v.validTo)};
  }
  function cleanRate(v) {
    if (!v || typeof v !== 'object') throw Error('Invalid catalogue rate.');
    const r = cleanLine(v);
    const from = date(v.from), to = date(v.to);
    if (!r.name.trim() || number(r.rate) === null || (from && to && from > to)) throw Error('Invalid catalogue rate.');
    return {id: r.id, name: r.name, city: r.city, destination: string(v.destination, 80), category: r.category,
      basis: r.basis, currency: r.currency, rate: r.rate, capacity: r.capacity, from, to};
  }
  function cleanDraft(v) {
    if (!v || typeof v !== 'object' || !Array.isArray(v.lines) || v.lines.length > 250) throw Error('Invalid draft.');
    const fx = Object.fromEntries(currencies.flatMap(c => number(v.fx?.[c], 0.00000001, 1e7) === null ? [] : [[c, Number(v.fx[c])]]));
    return {id: string(v.id, 80) || id(), reference: string(v.reference, 80), agent: string(v.agent),
      destination: string(v.destination, 80), arrival: date(v.arrival), departure: date(v.departure),
      status: choice(v.status, statuses, 'Draft'), adults: safeNum(v.adults), children: safeNum(v.children),
      infants: safeNum(v.infants), base: choice(v.base, currencies, 'THB'), fx,
      markupType: choice(v.markupType, ['Percent', 'Fixed booking', 'Fixed traveller'], 'Percent'),
      markup: safeNum(v.markup), lines: v.lines.map(cleanLine), updated: string(v.updated, 35)};
  }
  function readWorkspace(v) {
    if (!v || v.version !== 1 || !Array.isArray(v.drafts) || !Array.isArray(v.rates) ||
        v.drafts.length > 1000 || v.rates.length > 2000) throw Error('Invalid or oversized Costing Studio file.');
    const drafts = v.drafts.map(cleanDraft), rates = v.rates.map(cleanRate);
    if (new Set(drafts.map(x => x.id)).size !== drafts.length || new Set(rates.map(x => x.id)).size !== rates.length)
      throw Error('Duplicate records in file.');
    return {version: 1, drafts, rates};
  }
  function validRate(rate, dateValue) {
    if (!rate.from && !rate.to) return true;
    if (!isoDate(dateValue)) return false;
    return (!rate.from || dateValue >= rate.from) && (!rate.to || dateValue <= rate.to);
  }
  return {currencies, categories, bases, statuses, newLine, newDraft, calculate, cleanDraft, cleanRate, readWorkspace, validRate, id};
})();
if (typeof module !== 'undefined') module.exports = Costing;
