import base64, io, json, os, tempfile, unittest
from pathlib import Path
from server import make_app
P='testing-password-12345';T='simulated-token-abcdefghijklmnopqrstuvwxyz'
class TrackerTest(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory()
  self.db=Path(self.temp.name)/'tracker.sqlite'
  self.app=make_app(self.db,P,T)
  self.basic='Basic '+base64.b64encode(('owner:'+P).encode()).decode()
  self.bearer='Bearer '+T
  self.fixture={'offres':[{'id':'ex','entreprise':'Exemple','statut_candidature':'depot_confirme'}],'journal':[{'id':'e','offre_id':'ex','type':'depot','preuve':{'texte':'Confirmé'}}]}
 def tearDown(self): self.temp.cleanup()
 def req(self,path,method='GET',auth='',data=None,rev=None,origin='http://localhost'):
  raw=json.dumps(data).encode() if data is not None else b''
  env={'PATH_INFO':path,'REQUEST_METHOD':method,'HTTP_AUTHORIZATION':auth,
   'HTTP_ORIGIN':origin,'HTTP_HOST':'localhost','wsgi.url_scheme':'http','wsgi.input':io.BytesIO(raw),
   'CONTENT_LENGTH':str(len(raw)),'CONTENT_TYPE':'application/json','HTTP_IF_MATCH':rev}
  result=[]
  body=b''.join(self.app(env,lambda status,heads:result.extend([status,dict(heads)])))
  return int(result[0].split()[0]),result[1],json.loads(body) if result[1]['Content-Type']=='application/json' else body
 def test_sync_and_persistence(self):
  self.assertEqual(self.req('/healthz')[0],200)
  self.assertEqual(self.req('/api/v1/tracker')[0],401)
  self.assertEqual(self.req('/api/v1/tracker',auth=self.basic)[0],401)
  self.assertEqual(self.req('/',auth=self.bearer)[0],401)
  self.assertIn(b'Mes candidatures',self.req('/',auth=self.basic)[2])
  _,h,_=self.req('/ui/tracker',auth=self.basic)
  code,h,d=self.req('/ui/tracker','PUT',self.basic,self.fixture,h['ETag'])
  self.assertEqual(code,200)
  self.assertEqual(d['_historique_app'][-1]['auteur'],'owner')
  self.assertEqual(self.req('/api/v1/tracker',auth=self.bearer)[2]['journal'][0]['preuve']['texte'],'Confirmé')
  code,h,d=self.req('/api/v1/offres/ex','PATCH',self.bearer,{'statut_candidature':'en_entretien'},h['ETag'])
  self.assertEqual(code,200)
  self.assertEqual(d['_historique_app'][-1]['auteur'],'dot')
  self.assertEqual(self.req('/ui/offres/ex',auth=self.basic)[2]['statut_candidature'],'en_entretien')
  self.app=make_app(self.db,P,T)
  self.assertEqual(self.req('/ui/tracker',auth=self.basic)[2]['offres'][0]['statut_candidature'],'en_entretien')
 def test_conflicts_and_origin(self):
  self.assertEqual(self.req('/ui/tracker','PUT',self.basic,self.fixture,'"0"','https://foreign.example')[0],403)
  self.assertEqual(self.req('/api/v1/tracker','PUT',self.bearer,self.fixture,'"0"')[0],200)
  self.assertEqual(self.req('/api/v1/tracker','PUT',self.bearer,self.fixture,'"0"')[0],409)
  self.assertEqual(self.req('/api/v1/tracker','PUT',self.bearer,{'offres':[{'id':'a'},{'id':'a'}]},'"1"')[0],400)
  self.assertEqual(self.req('/api/v1/offres','POST',self.bearer,{'id':'ex'},'"1"')[0],409)
 def test_audit_cannot_be_forged_by_import(self):
  modified={**self.fixture,'_historique_app':[{'auteur':'imposteur'}]}
  self.assertEqual(self.req('/api/v1/tracker','PUT',self.bearer,modified,'"0"')[2]['_historique_app'][0]['auteur'],'dot')
if __name__=='__main__':unittest.main()
