import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from crm import save_case, save_agent, quote_payload, Problem, read_pdf
from crm_pricing import Job, Line, uid
from pypdf import PdfWriter
from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
from io import BytesIO


def pdf_sample(text):
    writer=PdfWriter()
    page=writer.add_blank_page(width=600,height=800)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
    stream=DecodedStreamObject()
    stream.set_data(('BT /F1 12 Tf 30 750 Td ('+text+') Tj ET').encode())
    page[NameObject('/Contents')]=writer._add_object(stream)
    out=BytesIO()
    writer.write(out)
    return out.getvalue()


class Intake(unittest.TestCase):
    def test_pdf(self):
        self.assertIn('Pattaya',read_pdf(pdf_sample('Day 1 - Pattaya pickup'))['text'])
        self.assertIn('error',read_pdf(pdf_sample('')))
        self.assertIn('error',read_pdf(b'%PDF-not-a-document'))

    def test_agent_history(self):
        state={'jobs':[],'rates':[]}
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        agent=dict(agency='Example Tours',person='Test',email='test@example.invalid')
        key=save_agent(state,dict(agent=agent))
        with self.assertRaises(Problem):
            save_agent(state,dict(agent=agent))
        job=Job(agentId=key,agent=agent['agency'],region='Thailand',base='THB',
                enquiry='Private enquiry',pendingDetails=True,airportMode='Private (PVT)',source='PDF')
        save_case(state,dict(job=job.model_dump(),status='Enquiry'),now)
        job.pendingDetails=False
        job.arrival='2026-06-01'
        job.markup='10'
        job.lines=[Line(name='Test arrival',category='Airport',rate='100',basis='Unit'),
                   Line(name='Test departure',category='Airport',day=job.nights+1,rate='100',basis='Unit')]
        save_case(state,dict(job=job.model_dump(),status='Approved',confirmed=True),now)
        self.assertEqual(len(state['jobs']),1)
        msg=quote_payload(state['jobs'][0])
        self.assertNotIn('Private enquiry',str(msg))
        self.assertNotIn('example.invalid',str(msg))
        self.assertEqual(msg['total'],'220.00')
        save_agent(state,dict(agent=dict(agent,id=key,agency='Updated Tours')))
        self.assertEqual(msg['agent'],quote_payload(state['jobs'][0])['agent'])
        job.id=uid()
        save_case(state,dict(job=job.model_dump(),status='Costing'),now)
        self.assertEqual(len(state['agents']),1)
        self.assertEqual(len(state['jobs']),2)
