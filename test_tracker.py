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
 def test_cv_library_exact_files_and_confirmed_send(self):
  code,h,d=self.req('/api/v1/tracker','PUT',self.bearer,self.fixture,'"0"')
  self.assertEqual(code,200)
  pdf=b'%PDF-1.4\n%%EOF'
  cv={'pdf_base64':base64.b64encode(pdf).decode(),'famille':'Backend','titre':'Exemple','description':'Java et Spring','nom_fichier':'CV exemple.pdf'}
  code,h,d=self.req('/api/v1/cvs','POST',self.bearer,cv,h['ETag'])
  self.assertEqual(code,200)
  cv_id=d['cvs'][0]['id']; rev=h['ETag']
  self.assertEqual(d['cvs'][0]['version'],1)
  code,h,d=self.req('/api/v1/cvs','POST',self.bearer,{**cv,'famille':'Autre'},rev)
  self.assertEqual((code,h['ETag'],h['X-CV-Duplicate'],len(d['cvs'])),(200,rev,'true',1))
  self.assertEqual(self.req('/ui/cvs/'+cv_id+'/pdf',auth=self.basic)[2],pdf)
  self.assertEqual(self.req('/ui/cvs/'+cv_id+'/pdf')[0],401)
  self.assertEqual(self.req('/api/v1/cvs/'+cv_id+'/pdf',auth=self.basic)[0],401)
  self.assertEqual(self.req('/ui/cvs/'+cv_id+'/pdf','PATCH',self.basic,{'description':'x'},rev)[0],405)
  code,h,d=self.req('/api/v1/offres/ex','PATCH',self.bearer,{'cv_prepare_id':cv_id},rev)
  self.assertEqual(code,200); self.assertFalse(d['envois_cv'])
  sent={'offre_id':'ex','cv_id':cv_id,'date':'2024-01-03','canal':'Portail','preuve':'Réception confirmée'}
  code,h,d=self.req('/api/v1/envois_cv','POST',self.bearer,sent,h['ETag'])
  self.assertEqual(code,200)
  self.assertEqual(d['envois_cv'][0]['cv_id'],cv_id)
  self.assertEqual(d['_historique_app'][-1]['offre_id'],'ex')
  code,h,d=self.req('/api/v1/envois_cv','POST',self.bearer,{**sent,'canal':'PORTAIL'},h['ETag'])
  self.assertEqual((code,h['X-CV-Duplicate'],len(d['envois_cv'])),(200,'true',1))
  code,h,d=self.req('/api/v1/cvs','POST',self.bearer,{**cv,'pdf_base64':base64.b64encode(pdf+b'\nversion2').decode()},h['ETag'])
  self.assertEqual((code,d['cvs'][1]['version']),(200,2))
  code,h,d=self.req('/ui/tracker','PUT',self.basic,{**self.fixture,'cvs':[],'envois_cv':[]},h['ETag'])
  self.assertEqual((code,len(d['cvs']),len(d['envois_cv'])),(200,2,1))
  self.app=make_app(self.db,P,T)
  self.assertEqual(self.req('/api/v1/cvs/'+cv_id+'/pdf',auth=self.bearer)[2],pdf)
if __name__=='__main__':unittest.main()
