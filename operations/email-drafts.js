// Company Gmail compose handoff. No OAuth tokens, mailbox access or send API.
const COMPANY_GMAIL='wandernestdmc@gmail.com';
function companyGmailUrl(to,subject,body){
  to=String(to||'').trim();subject=String(subject||'').trim();body=String(body||'').trim();
  if(!/^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/.test(to)||to.length>254)throw Error('Enter one valid recipient email.');
  if(!subject||subject.length>200||/[\r\n]/.test(subject))throw Error('Enter a subject of up to 200 characters.');
  const url=new URL('https://mail.google.com/mail/');
  for(const [k,v] of Object.entries({authuser:COMPANY_GMAIL,view:'cm',fs:'1',to,su:subject,body}))url.searchParams.set(k,v);
  if(url.href.length>14000)throw Error('Long draft: copy the message, then use Open Gmail without body and paste it there.');
  return url.href;
}
function openCompanyGmail(to,subject,body){
  window.open(companyGmailUrl(to,subject,body),'_blank','noopener,noreferrer');
}
