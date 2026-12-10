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
 def test_offer_priority_sync_and_validation(self):
  api='/api/v1/offres/ex'; ui='/ui/offres/ex'
  self.assertIn(b'priority-filter',self.req('/',auth=self.basic)[2])
  self.assertEqual(self.req('/api/v1/tracker','PUT',self.bearer,self.fixture,'"0"')[0],200)
  code,h,b=self.req(api,'PATCH',self.bearer,{'priorite':'P1','note_sur_10':8},'"1"')
  self.assertEqual(code,200)
  self.assertEqual(self.req(ui,auth=self.basic)[2]['note_sur_10'],8)
  for invalid in [True,'7',7.0,-1,11,[]]:
   self.assertEqual(self.req(api,'PATCH',self.bearer,{'note_sur_10':invalid},h['ETag'])[0],400)
  self.assertEqual(self.req(api,'PATCH',self.bearer,{'priorite':'P3'},h['ETag'])[0],400)
  code,h,b=self.req(ui,'PATCH',self.basic,{'priorite':'P2','note_sur_10':0},h['ETag'])
  self.assertEqual(code,200)
  code,h,b=self.req(api,'PATCH',self.bearer,{'pertinence':'Exemple'},h['ETag'])
  self.assertEqual((code,b['offres'][0]['priorite'],b['offres'][0]['note_sur_10']),(200,'P2',0))
  code,h,b=self.req(ui,'PATCH',self.basic,{'priorite':None,'note_sur_10':None},h['ETag'])
  self.assertEqual((code,b['offres'][0]['priorite'],b['offres'][0]['note_sur_10']),(200,None,None))
  self.app=make_app(self.db,P,T)
  self.assertEqual(self.req(api,auth=self.bearer)[2]['entreprise'],'Exemple')
 def test_ai_profile_sync_privacy_and_conflicts(self):
  api='/api/v1/ai-profile'; ui='/ui/ai-profile'
  content={'profil':'Ingénieur Java', 'style':'Direct, sans plan imposé', 'retours':'Exemple <script> littéral'}
  self.assertEqual(self.req(api)[0],401)
  self.assertEqual(self.req(api,auth=self.basic)[0],401)
  self.assertEqual(self.req(ui,auth=self.bearer)[0],401)
  self.assertIn(b'Profil IA',self.req('/',auth=self.basic)[2])
  code,headers,initial=self.req(api,auth=self.bearer)
  self.assertEqual((code,headers['Cache-Control'],initial['profil']),(200,'no-store',''))
  etag=headers['ETag']
  self.assertEqual(self.req(ui,'PUT',self.basic,content,etag,origin='https://foreign.example')[0],403)
  self.assertEqual(self.req(ui,'PUT',self.basic,{**content,'style':False},etag)[0],400)
  self.assertEqual(self.req(ui,'PUT',self.basic,{**content,'style':'x'*8001},etag)[0],400)
  self.assertEqual(self.req(ui,'PUT',self.basic,content)[0],409)
  code,headers,updated=self.req(api,'PUT',self.bearer,content,etag)
  self.assertEqual((code,updated['style'],updated['updated_by']),(200,content['style'],'dot'))
  self.assertEqual(self.req(ui,'PUT',self.basic,content,etag)[0],409)
  edited=content | {'retours':'Ne pas raconter tous les projets.'}
  code,_,data=self.req(ui,'PUT',self.basic,edited,headers['ETag'])
  self.assertEqual((code,data['updated_by']),(200,'owner'))
  self.assertNotIn('Profil IA',self.req('/api/v1/tracker',auth=self.bearer)[2])
  self.assertNotIn(content['profil'],json.dumps(self.req('/api/v1/tracker',auth=self.bearer)[2],ensure_ascii=False))
  self.assertEqual(self.req('/ui/tracker','PUT',self.basic,self.fixture,'"0"')[0],200)
  self.app=make_app(self.db,P,T)
  self.assertEqual(self.req(api,auth=self.bearer)[2]['retours'],edited['retours'])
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
 def test_dot_live_status_and_owner_queue(self):
  self.assertEqual(self.req('/ui/dot-status')[0],401)
  self.assertEqual(self.req('/api/v1/dot-tasks',auth=self.basic)[0],401)
  self.assertEqual(self.req('/ui/dot-status',auth=self.basic)[2],None)
  status={'etat':'formulaire','message':'Je remplis le formulaire.','reprise_le':'2027-01-03T08:30:00+01:00'}
  self.assertEqual(self.req('/ui/dot-status','PUT',self.basic,status)[0],405)
  code,_,data=self.req('/api/v1/dot-status','PUT',self.bearer,status)
  self.assertEqual((code,data['reprise_le']),(200,'2027-01-03T07:30:00+00:00'))
  self.assertEqual(self.req('/ui/dot-status',auth=self.basic)[2],data)
  self.assertEqual(self.req('/api/v1/dot-status','PUT',self.bearer,{**status,'reprise_le':'2027-01-03'} )[0],400)
  self.assertEqual(self.req('/api/v1/dot-status','PUT',self.bearer,{**status,'etat':'inconnu'})[0],400)
  self.assertEqual(self.req('/api/v1/tracker',auth=self.bearer)[1]['ETag'],'"0"')
  self.assertEqual(self.req('/api/v1/tracker','PUT',self.bearer,self.fixture,'"0"')[0],200)
  task={'title':'Joindre le CV','instruction':'Ajoute le PDF V9.','offre_id':'ex','url':'https://example.org/a'}
  path='/api/v1/dot-tasks/pdf'
  self.assertEqual(self.req(path,'PUT',self.bearer,{**task,'url':'https://owner:password@example.org'})[0],400)
  self.assertEqual(self.req(path,'PUT',self.bearer,{**task,'offre_id':'inconnue'})[0],404)
  self.assertEqual(self.req(path,'PUT',self.bearer,task)[0],200)
  self.assertEqual(self.req('/api/v1/dot-tasks/other','PUT',self.bearer,{**task,'title':'Autre'})[0],200)
  self.assertEqual(len(self.req('/ui/dot-tasks',auth=self.basic)[2]),2)
  self.assertEqual(self.req('/ui/dot-tasks/pdf','PUT',self.basic,{'done':True},origin='https://foreign.example')[0],403)
  self.assertEqual(self.req('/ui/dot-tasks/pdf','PUT',self.basic,{'done':True,'title':'X'})[0],400)
  self.assertTrue(self.req('/ui/dot-tasks/pdf','PUT',self.basic,{'done':True})[2]['done'])
  self.assertTrue(self.req(path,'PUT',self.bearer,task)[2]['done'])
  self.assertEqual(self.req('/api/v1/tracker','PUT',self.bearer,self.fixture,'"1"')[0],200)
  self.app=make_app(self.db,P,T)
  self.assertEqual(self.req('/ui/dot-status',auth=self.basic)[2]['message'],status['message'])
  done=next(t for t in self.req('/ui/dot-tasks',auth=self.basic)[2] if t['id']=='pdf')
  self.assertTrue(done['done'])
  self.assertIsNotNone(done['done_at'])
  self.assertFalse(self.req('/ui/dot-tasks/pdf','PUT',self.basic,{'done':False})[2]['done'])
 def test_owner_creates_and_edits_scoped_actions(self):
  self.assertEqual(self.req('/api/v1/tracker','PUT',self.bearer,self.fixture,'"0"')[0],200)
  path='/ui/dot-tasks'
  data={'title':'Préparer l’entretien','instruction':'Rassembler les notes sur le poste.','offre_id':'ex'}
  self.assertEqual(self.req(path,'POST',data=data)[0],401)
  self.assertEqual(self.req(path,'POST',self.basic,data,origin='https://foreign.example')[0],403)
  self.assertEqual(self.req(path,'POST',self.basic,{**data,'offre_id':'autre'})[0],404)
  self.assertEqual(self.req(path,'POST',self.basic,{**data,'offre_id':''})[0],400)
  self.assertEqual(self.req(path,'POST',self.basic,{**data,'instruction':'  '})[0],400)
  self.assertEqual(self.req(path,'POST',self.basic,{**data,'auteur':'dot'})[0],400)
  self.assertEqual(self.req('/api/v1/dot-tasks','POST',self.bearer,data)[0],405)
  code,_,task=self.req(path,'POST',self.basic,data)
  self.assertEqual((code,task['auteur'],task['offre_id'],task['done']),(200,'owner','ex',False))
  self.assertRegex(task['id'],r'^owner-[0-9a-f]{24}$')
  self.assertEqual(self.req('/api/v1/dot-tasks',auth=self.bearer)[2],[task])
  ident=task['id']
  self.assertEqual(self.req('/api/v1/dot-tasks/'+ident,'PUT',self.bearer,data)[0],403)
  self.assertEqual(self.req(path+'/introuvable','PUT',self.basic,{'title':'X','instruction':'Y'})[0],404)
  self.assertEqual(self.req(path+'/'+ident,'PUT',self.basic,{**data,'offre_id':'autre'})[0],400)
  private={'title':'Appeler le recruteur','instruction':'Confirmer la date de l’appel.'}
  self.assertEqual(self.req(path+'/'+ident,'PUT',self.basic,private,origin='https://foreign.example')[0],403)
  self.assertTrue(self.req(path+'/'+ident,'PUT',self.basic,{'done':True})[2]['done'])
  code,_,edited=self.req(path+'/'+ident,'PUT',self.basic,private)
  self.assertEqual((code,edited['title'],edited['instruction'],edited['offre_id'],edited['done']),
                   (200,private['title'],private['instruction'],'ex',True))
  code,_,dot=self.req('/api/v1/dot-tasks/dot-action','PUT',self.bearer,data)
  self.assertEqual((code,dot['auteur']),(200,'dot'))
  self.assertEqual(self.req(path+'/dot-action','PUT',self.basic,private)[0],403)
  self.assertTrue(self.req(path+'/dot-action','PUT',self.basic,{'done':True})[2]['done'])
  self.app=make_app(self.db,P,T)
  self.assertEqual(self.req('/api/v1/tracker',auth=self.bearer)[1]['ETag'],'"1"')
  self.assertIn(edited,self.req(path,auth=self.basic)[2])
if __name__=='__main__':unittest.main()
