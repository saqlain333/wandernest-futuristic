"""Extract selectable text only. No document storage, URLs or external services."""
import sys


def extract(raw):
    from io import BytesIO
    from pypdf import PdfReader
    if not raw.startswith(b'%PDF-'):
        raise ValueError()
    pdf=PdfReader(BytesIO(raw))
    if pdf.is_encrypted:
        return {'error':'Use an unlocked PDF or paste the itinerary.'}
    if not 1<=len(pdf.pages)<=30:
        return {'error':'Choose a PDF of 1–30 pages.'}
    pages=[]
    empty=[]
    for number,page in enumerate(pdf.pages,1):
        text=(page.extract_text() or '').replace('\x00','').strip()
        if not text:
            empty.append(number)
        pages.append(text)
        if sum(map(len,pages))>60000:
            return {'error':'Select only the itinerary pages or paste the relevant text.'}
    text='\n\n'.join(pages).strip()
    if len(text)<5:
        return {'error':'No selectable text. Paste text from the scan or choose a searchable PDF.'}
    return {'text':text,'pages':len(pages),'empty':empty}


if __name__=='__main__':
    import resource
    import json
    resource.setrlimit(resource.RLIMIT_AS,(220*1024*1024,220*1024*1024))
    resource.setrlimit(resource.RLIMIT_CPU,(7,8))
    try:
        result=extract(sys.stdin.buffer.read(4_000_001))
    except Exception:
        result={'error':'Unable to read this PDF. Try an unlocked text PDF or paste the itinerary.'}
    print(json.dumps(result,ensure_ascii=True))
