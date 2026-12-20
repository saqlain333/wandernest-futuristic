import sys,json,asyncio,unittest
from pathlib import Path
from datetime import datetime,timezone
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'travel-ai'))
from crm_learning import save_rule,preferences
from crm_assistant import propose
from crm_store import pack,unpack
from cryptography.fernet import Fernet

class Learning(unittest.TestCase):
    def test_scope_activation_persistence(self):
        state={'jobs':[],'rates':[{'name':'private rate'}]}
        now=datetime.now(timezone.utc)
        bali='On hotel change day combine sightseeing with vehicle disposal.'
        global_rule='Keep airport transfers free of standalone guide services.'
        rule_id=save_rule(state,dict(region='Bali',instruction=bali,enabled=True),now)
        save_rule(state,dict(region='All destinations',instruction=global_rule,enabled=True),now)
        self.assertEqual(set(preferences(state,'Bali')),{bali,global_rule})
        self.assertEqual(preferences(state,'Thailand'),[global_rule])
        key=Fernet.generate_key()
        state=unpack(pack(state,key),key)
        save_rule(state,dict(id=rule_id,region='Bali',instruction=bali,enabled=False),now)
        self.assertEqual(preferences(state,'Bali'),[global_rule])
        self.assertEqual(state['rates'],[{'name':'private rate'}])
        for invalid in ('Email guest test@example.com','Supplier cost 100 THB','Use password for admin'):
            with self.assertRaises(ValueError):save_rule(state,dict(region='Bali',instruction=invalid,enabled=True),now)
    def test_ai_receives_only_enabled_rules(self):
        class AI:
            async def create(self,**kwargs):
                body=json.loads(kwargs['messages'][1]['content'])
                self.assertEqual(body['approved_travel_preferences'],['Preserve hotel transfers.'])
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(
                    {'region':'Bali','stops':[{'city':'Kuta','nights':2}],'adults':2,'children':0,'infants':0,'services':[{'day':1,'name':'Airport pickup'}]})))])
        ai=AI()
        ai.assertEqual=self.assertEqual
        result=asyncio.run(propose(SimpleNamespace(chat=SimpleNamespace(completions=ai)),'test','Bali','2 Kuta',rules=['Preserve hotel transfers.']))
        self.assertEqual(result['region'],'Bali')

if __name__=='__main__':unittest.main()
