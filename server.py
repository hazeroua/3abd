"""Small single-owner application tracker."""
import base64, hashlib, hmac, json, os, re, secrets, sqlite3, threading
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from wsgiref.simple_server import make_server, WSGIServer, WSGIRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import quote, unquote, urlsplit
ROOT=Path(__file__).parent
KEYS=('offres','contacts','messages','documents','journal')
LIMIT=5*1024*1024
CV_LIMIT=3*1024*1024
CV_TOTAL_LIMIT=64*1024*1024
DOT_STATES=frozenset(('recherche','preparation','formulaire','attente','termine','pause'))
TASK_ID=re.compile(r'[A-Za-z0-9._-]{1,140}')
def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def jsontext(d): return json.dumps(d,ensure_ascii=False,allow_nan=False)
def initial(): return dict(schema_version='1.0',mis_a_jour_le=None,_historique_app=[],cvs=[],envois_cv=[],**{k:[] for k in KEYS})
def check_priority(offer):
    p=offer.get('priorite')
    if p is not None and p not in ('P1','P2'):
        raise Problem('400 Bad Request','Priorité attendue : P1, P2 ou null.')
    score=offer.get('note_sur_10')
    if score is not None and (type(score) is not int or not 0<=score<=10):
        raise Problem('400 Bad Request','La note doit être un entier de 0 à 10 ou null.')

def checked(d):
    if not isinstance(d,dict) or not isinstance(d.get('offres'),list):
        raise ValueError('Le JSON doit contenir une liste « offres ».')
    for key in KEYS:
        items=d.setdefault(key,[])
        if not isinstance(items,list): raise ValueError(f'« {key} » doit être une liste.')
        ids=set()
        for row in items:
            if not isinstance(row,dict) or not isinstance(row.get('id'),str) or not row['id'] or row['id'] in ids:
                raise ValueError(f'Identifiant absent ou en double dans « {key} ».')
            if key=='offres':check_priority(row)
            ids.add(row['id'])
    return d

class Problem(Exception):
    def __init__(self,status,reason): self.status,self.reason=status,reason

def cv_text(obj, key, limit, required=True):
    val=obj.get(key,'')
    if not isinstance(val,str): raise ValueError(f'« {key} » doit être du texte.')
    val=val.strip()
    if len(val)>limit or (required and not val):
        raise Problem('400 Bad Request',f'Vérifie le champ « {key} ».')
    return val

def make_app(db,password,token,user='owner'):
    if len(password)<16 or len(token)<32 or password==token:
        raise RuntimeError('TRACKER_PASSWORD (16+) et TRACKER_API_TOKEN (32+), distincts, sont obligatoires')
    db=Path(db); db.parent.mkdir(parents=True,exist_ok=True)
    def connect():
        cx=sqlite3.connect(db,timeout=10)
        cx.execute('PRAGMA busy_timeout=10000')
        return cx
    with connect() as cx:
        cx.execute('PRAGMA journal_mode=WAL')
        cx.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL, rev INTEGER NOT NULL)')
        cx.execute('CREATE TABLE IF NOT EXISTS cv_pdf (sha TEXT PRIMARY KEY, data BLOB NOT NULL)')
        cx.execute('CREATE TABLE IF NOT EXISTS dot_status (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)')
        cx.execute('CREATE TABLE IF NOT EXISTS dot_tasks (id TEXT PRIMARY KEY, body TEXT NOT NULL)')
        cx.execute('CREATE TABLE IF NOT EXISTS ai_profile (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL, rev INTEGER NOT NULL)')
        cx.execute('INSERT OR IGNORE INTO state VALUES (1,?,0)',(jsontext(initial()),))
    basic='Basic '+base64.b64encode(f'{user}:{password}'.encode()).decode()
    bearer='Bearer '+token
    lock=threading.Lock(); failures=defaultdict(deque)
    def auth(e,kind):
        value=e.get('HTTP_AUTHORIZATION','')
        equal=lambda v:hmac.compare_digest(value.encode(),v.encode())
        if kind=='api' and equal(bearer):return 'dot'
        if kind!='api' and equal(basic):return 'owner'
        if kind=='api':return None
        return None
    def response(start,status,payload,kind='application/json',extras=None):
        data=payload if isinstance(payload,bytes) else jsontext(payload).encode()
        heads=[('Content-Type',kind),('Content-Length',str(len(data))),('Cache-Control','no-store'),
            ('X-Content-Type-Options','nosniff'),('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),
            ('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")]
        start(status,heads+(extras or []));return [data]
    def app(e,start):
        path=e.get('PATH_INFO','/'); method=e['REQUEST_METHOD']
        out=lambda status,payload,kind='application/json',extras=None:response(start,status,payload,kind,extras)
        if path=='/healthz' and method=='GET':return out('200 OK',{'ok':True})
        public_api=path.startswith('/api/v1'); ui=path.startswith('/ui'); actor=auth(e,'api' if public_api else 'ui')
        if not actor:
            ip=e.get('REMOTE_ADDR',''); t=monotonic()
            with lock:
                if len(failures)>2048: failures.clear()
                q=failures[ip]
                while q and q[0]<t-60:q.popleft()
                if len(q)>=20:return out('429 Too Many Requests',{'error':'Trop de tentatives. Réessaie dans une minute.'})
                q.append(t)
            hdr=[] if public_api else [('WWW-Authenticate','Basic realm="Suivi prive", charset="UTF-8"')]
            return out('401 Unauthorized',{'error':'Authentification requise.'},extras=hdr)
        try:
            if not (public_api or ui):
                asset={'/':('index.html','text/html'),'/app.js':('app.js','application/javascript'),'/style.css':('style.css','text/css')}.get(path)
                if method=='GET' and asset:return out('200 OK',(ROOT/asset[0]).read_bytes(),asset[1]+'; charset=utf-8')
                raise Problem('404 Not Found','Page introuvable.')
            route=path.removeprefix('/api/v1') if public_api else path.removeprefix('/ui')
            parts=route.strip('/').split('/')
            # Keep the private profile out of application exports, imports and public code.
            if route == '/ai-profile':
                fields={'profil':8000,'style':8000,'retours':16000}
                if method=='GET':
                    with connect() as cx:
                        row=cx.execute('SELECT body,rev FROM ai_profile WHERE id=1').fetchone()
                    body,rev=row if row else (jsontext(dict.fromkeys(fields,'') | {'updated_at':None,'updated_by':None}),0)
                    return out('200 OK',json.loads(body),extras=[('ETag',f'"{rev}"')])
                if method!='PUT':raise Problem('405 Method Not Allowed','Méthode non autorisée.')
                if ui:
                    origin=os.getenv('TRACKER_ORIGIN','').rstrip('/') or e.get('wsgi.url_scheme','http')+'://'+e.get('HTTP_HOST','')
                    if e.get('HTTP_ORIGIN')!=origin:raise Problem('403 Forbidden','Origine non autorisée.')
                if e.get('CONTENT_TYPE','').split(';')[0].strip().lower()!='application/json':
                    raise Problem('415 Unsupported Media Type','application/json requis.')
                size=int(e.get('CONTENT_LENGTH') or '0')
                if not 1<=size<=200000:raise Problem('413 Content Too Large','Requête trop volumineuse ou vide.')
                data=json.loads(e['wsgi.input'].read(size))
                if not isinstance(data,dict) or set(data)!=set(fields):
                    raise Problem('400 Bad Request','Le profil, le style et les retours sont attendus.')
                if any(not isinstance(data[k],str) or len(data[k])>limit for k,limit in fields.items()):
                    raise Problem('400 Bad Request','Un champ dépasse sa limite ou ne contient pas du texte.')
                supplied=e.get('HTTP_IF_MATCH')
                saved=data | {'updated_at':now(),'updated_by':actor}
                with connect() as cx:
                    cx.execute('BEGIN IMMEDIATE')
                    row=cx.execute('SELECT rev FROM ai_profile WHERE id=1').fetchone()
                    rev=row[0] if row else 0
                    if supplied!=f'"{rev}"':
                        raise Problem('409 Conflict','Le profil a changé. Copie tes modifications avant de recharger.')
                    cx.execute('INSERT INTO ai_profile VALUES (1,?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body,rev=excluded.rev',
                               (jsontext(saved),rev+1))
                return out('200 OK',saved,extras=[('ETag',f'"{rev+1}"')])
            # This lightweight feed does not change the tracker revision or its drafts.
            if parts[0] in ('dot-status','dot-tasks'):
                is_status=parts[0]=='dot-status'
                if len(parts)>2 or (is_status and len(parts)!=1):
                    raise Problem('404 Not Found','Ressource inconnue.')
                ident=parts[1] if len(parts)==2 else None
                if ident is not None and not TASK_ID.fullmatch(ident):
                    raise Problem('404 Not Found','Ressource inconnue.')
                if method=='GET' and ident is None:
                    with connect() as cx:
                        if is_status:
                            row=cx.execute('SELECT body FROM dot_status WHERE id=1').fetchone()
                            result=json.loads(row[0]) if row else None
                        else:
                            result=[json.loads(row[0]) for row in cx.execute('SELECT body FROM dot_tasks ORDER BY rowid DESC')]
                    return out('200 OK',result)
                create_owner_task=ui and not is_status and ident is None and method=='POST'
                if not create_owner_task and (method!='PUT' or (not is_status and ident is None) or (ui and is_status)):
                    raise Problem('405 Method Not Allowed','Méthode non autorisée.')
                if ui:
                    origin=e.get('HTTP_ORIGIN','')
                    host=os.getenv('TRACKER_ORIGIN','').rstrip('/') or e.get('wsgi.url_scheme','http')+'://'+e.get('HTTP_HOST','')
                    if origin!=host:raise Problem('403 Forbidden','Origine non autorisée.')
                if e.get('CONTENT_TYPE','').split(';')[0].strip().lower()!='application/json':
                    raise Problem('415 Unsupported Media Type','application/json requis.')
                n=int(e.get('CONTENT_LENGTH') or '0')
                if not 1<=n<=8192:raise Problem('413 Content Too Large','Requête trop volumineuse ou vide.')
                data=json.loads(e['wsgi.input'].read(n))
                if not isinstance(data,dict):raise ValueError('Objet JSON attendu.')
                stamp=now()
                if is_status:
                    status=cv_text(data,'etat',30)
                    if status not in DOT_STATES:raise Problem('400 Bad Request','État inconnu.')
                    resume=cv_text(data,'reprise_le',40,False)
                    if resume:
                        if 'T' not in resume:raise Problem('400 Bad Request','Date de reprise invalide.')
                        date=datetime.fromisoformat(resume.replace('Z','+00:00'))
                        if date.utcoffset() is None:raise Problem('400 Bad Request','Date de reprise sans fuseau.')
                        resume=date.astimezone(timezone.utc).isoformat(timespec='seconds')
                    result=dict(etat=status,message=cv_text(data,'message',400),reprise_le=resume or None,updated_at=stamp)
                    with connect() as cx:
                        cx.execute('INSERT INTO dot_status VALUES (1,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(jsontext(result),))
                else:
                    completion=set(data)=={'done'}
                    if 'done' in data and type(data['done']) is not bool:
                        raise Problem('400 Bad Request','État de tâche invalide.')
                    if ui:
                        expected={'title','instruction','offre_id'} if create_owner_task else {'title','instruction'}
                        if not ((not create_owner_task and completion) or set(data)==expected):
                            raise Problem('400 Bad Request','Vérifie les champs de l’action.')
                        if create_owner_task: ident='owner-'+secrets.token_hex(12)
                    elif ident.startswith('owner-'):
                        raise Problem('403 Forbidden','Cette action appartient au propriétaire.')
                    with connect() as cx:
                        cx.execute('BEGIN IMMEDIATE')
                        row=cx.execute('SELECT body FROM dot_tasks WHERE id=?',(ident,)).fetchone()
                        previous=json.loads(row[0]) if row else {}
                        if ui and not create_owner_task and not previous:
                            raise Problem('404 Not Found','Tâche introuvable.')
                        if ui and not create_owner_task:
                            if completion:
                                result={**previous,'done':data['done'],'updated_at':stamp}
                            else:
                                if previous.get('auteur')!='owner':
                                    raise Problem('403 Forbidden','Tu peux modifier uniquement les actions que tu as créées.')
                                result={**previous,'title':cv_text(data,'title',120),
                                    'instruction':cv_text(data,'instruction',500),'updated_at':stamp}
                        else:
                            url=cv_text(data,'url',700,False)
                            if url:
                                u=urlsplit(url)
                                if u.scheme!='https' or not u.hostname or u.username is not None or any(c.isspace() or ord(c)<32 for c in url):
                                    raise Problem('400 Bad Request','Lien HTTPS invalide.')
                            offer=cv_text(data,'offre_id',140,create_owner_task)
                            if offer and not TASK_ID.fullmatch(offer):raise Problem('400 Bad Request','Identifiant d’offre invalide.')
                            if offer:
                                tracker=json.loads(cx.execute('SELECT body FROM state WHERE id=1').fetchone()[0])
                                if not any(o['id']==offer for o in tracker['offres']):
                                    raise Problem('404 Not Found','Offre introuvable.')
                            if not previous and cx.execute('SELECT COUNT(*) FROM dot_tasks').fetchone()[0]>=250:
                                raise Problem('409 Conflict','Limite de 250 tâches atteinte.')
                            result=dict(id=ident,title=cv_text(data,'title',120),instruction=cv_text(data,'instruction',500),
                                offre_id=offer or None,url=url or None,done=data.get('done',previous.get('done',False)),
                                updated_at=stamp,auteur=actor,created_at=previous.get('created_at',stamp))
                        if result['done']:
                            result['done_at']=previous.get('done_at') or stamp
                        else:
                            result['done_at']=None
                        cx.execute('INSERT INTO dot_tasks VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',(ident,jsontext(result)))
                return out('200 OK',result)
            if parts[0] not in ('tracker','cvs','envois_cv') and parts[0] not in KEYS:raise Problem('404 Not Found','Ressource inconnue.')
            if (len(parts)>2 and not (len(parts)==3 and parts[0]=='cvs' and parts[2]=='pdf')) or (parts[0]=='tracker' and len(parts)!=1):raise Problem('404 Not Found','Ressource inconnue.')
            key=parts[0]; ident=unquote(parts[1]) if len(parts)>1 else None
            if method=='GET':
                with connect() as cx:
                    body,rev=cx.execute('SELECT body,rev FROM state WHERE id=1').fetchone()
                    if len(parts)==3:
                        pdf=cx.execute('SELECT data FROM cv_pdf WHERE sha=?',(ident,)).fetchone()
                        if pdf is None: raise Problem('404 Not Found','PDF introuvable.')
                        cv=next((x for x in json.loads(body).get('cvs',[]) if x['id']==ident),None)
                        if cv is None: raise Problem('404 Not Found','PDF introuvable.')
                        nom=cv['nom_fichier'].replace(chr(92),'/').split('/')[-1]
                        nom=nom if nom.lower().endswith('.pdf') else 'CV.pdf'
                        disposition=f"attachment; filename=CV-{ident[:12]}.pdf; filename*=UTF-8''{quote(nom,safe='')}"
                        return out('200 OK',pdf[0],'application/pdf',[('Content-Disposition',disposition)])
                d=json.loads(body)
                if key=='tracker': result=d
                elif ident is None: result=d.get(key,[])
                else:
                    result=next((x for x in d.get(key,[]) if x['id']==ident),None)
                    if result is None:raise Problem('404 Not Found','Élément introuvable.')
                return out('200 OK',result,extras=[('ETag',f'"{rev}"')])
            if method not in ('PUT','POST','PATCH'):raise Problem('405 Method Not Allowed','Méthode non autorisée.')
            if ui:
                origin=e.get('HTTP_ORIGIN','')
                host=os.getenv('TRACKER_ORIGIN','').rstrip('/')
                if not host:host=e.get('wsgi.url_scheme','http')+'://'+e.get('HTTP_HOST','')
                if origin!=host:raise Problem('403 Forbidden','Origine non autorisée.')
            if e.get('CONTENT_TYPE','').split(';')[0].strip().lower()!='application/json':
                raise Problem('415 Unsupported Media Type','application/json requis.')
            try: n=int(e.get('CONTENT_LENGTH') or '0')
            except ValueError: n=0
            if n<1 or n>LIMIT:raise Problem('413 Content Too Large','Fichier trop volumineux ou vide (5 Mio max).')
            payload=json.loads(e['wsgi.input'].read(n))
            if not isinstance(payload,dict):raise ValueError('Objet JSON attendu.')
            with connect() as cx:
                cx.execute('BEGIN IMMEDIATE')
                old,rev=cx.execute('SELECT body,rev FROM state WHERE id=1').fetchone()
                if e.get('HTTP_IF_MATCH')!=f'"{rev}"':
                    raise Problem('409 Conflict','Le suivi a changé. Recharge avant de réessayer.')
                d=json.loads(old); audit=d.get('_historique_app',[])
                cvs=d.setdefault('cvs',[]); sends=d.setdefault('envois_cv',[])
                if key=='tracker' and method=='PUT':
                    d=checked(payload); d['cvs']=cvs; d['envois_cv']=sends
                    action='Import du suivi JSON'; item=None
                elif key=='cvs' and method=='POST' and ident is None:
                    famille=cv_text(payload,'famille',100)
                    titre=cv_text(payload,'titre',140)
                    description=cv_text(payload,'description',1400)
                    nom=cv_text(payload,'nom_fichier',180)
                    encoded=payload.get('pdf_base64','')
                    if not isinstance(encoded,str): raise ValueError('PDF attendu.')
                    pdf=base64.b64decode(encoded,validate=True)
                    if len(pdf)>CV_LIMIT:
                        raise Problem('413 Content Too Large','PDF de 3 Mio maximum.')
                    if not pdf.startswith(b'%PDF-') or b'%%EOF' not in pdf[-2048:]:
                        raise Problem('400 Bad Request','Le fichier doit être un PDF.')
                    item=hashlib.sha256(pdf).hexdigest()
                    duplicate=next((c for c in cvs if c['id']==item),None)
                    if duplicate:
                        return out('200 OK',d,extras=[('ETag',f'"{rev}"'),('X-CV-Duplicate','true')])
                    used=cx.execute('SELECT COALESCE(SUM(length(data)),0) FROM cv_pdf').fetchone()[0]
                    if used+len(pdf)>CV_TOTAL_LIMIT:
                        raise Problem('413 Content Too Large','Bibliothèque limitée à 64 Mio.')
                    siblings=[c for c in cvs if c['famille'].casefold()==famille.casefold()]
                    if siblings: famille=siblings[0]['famille']
                    requested=payload.get('version')
                    enabled_versions={c['version'] for c in siblings}
                    if requested is not None and (type(requested)!=int or not 1<=requested<=9999):
                        raise Problem('400 Bad Request','La version doit être un entier de 1 à 9999.')
                    version=requested if requested is not None else max(enabled_versions,default=0)+1
                    if version in enabled_versions:
                        raise Problem('409 Conflict','Cette famille possède déjà cette version.')
                    cx.execute('INSERT INTO cv_pdf(sha,data) VALUES (?,?)',(item,pdf))
                    cvs.append(dict(id=item,famille=famille,titre=titre,description=description,
                        nom_fichier=nom,version=version,date=now(),auteur=actor,octets=len(pdf)))
                    action=f'CV ajouté : {titre} (V{version})'
                elif key=='cvs' and method=='PATCH' and ident is not None and len(parts)==2:
                    cv=next((c for c in cvs if c['id']==ident),None)
                    if not cv: raise Problem('404 Not Found','CV introuvable.')
                    for name,maxlen in [('titre',140),('description',1400)]:
                        if name in payload: cv[name]=cv_text(payload,name,maxlen)
                    action='Description du CV modifiée'; item=ident
                elif key=='envois_cv' and method=='POST' and ident is None:
                    offre_id=cv_text(payload,'offre_id',140)
                    cv_id=cv_text(payload,'cv_id',64)
                    canal=cv_text(payload,'canal',100)
                    date=cv_text(payload,'date',40)
                    try: sent=datetime.fromisoformat(date)
                    except ValueError: raise Problem('400 Bad Request','Date d’envoi invalide.')
                    if sent.date()>datetime.now(timezone.utc).date():
                        raise Problem('400 Bad Request','Enregistre seulement un envoi déjà effectué.')
                    date=sent.date().isoformat()
                    preuve=cv_text(payload,'preuve',1200,False)
                    offer=next((o for o in d['offres'] if o['id']==offre_id),None)
                    cv=next((c for c in cvs if c['id']==cv_id),None)
                    if offer is None or cv is None:
                        raise Problem('404 Not Found','Offre ou version du CV introuvable.')
                    item=hashlib.sha256(jsontext([offre_id,cv_id,canal.casefold(),date]).encode()).hexdigest()
                    if any(x['id']==item for x in sends):
                        return out('200 OK',d,extras=[('ETag',f'"{rev}"'),('X-CV-Duplicate','true')])
                    sends.append(dict(id=item,offre_id=offre_id,cv_id=cv_id,canal=canal,date=date,
                        preuve=preuve,entreprise=offer.get('entreprise'),poste=offer.get('poste'),auteur=actor))
                    action=f"CV envoyé : {cv['titre']} (V{cv['version']})"
                elif key in KEYS and (method,ident is None) in [('POST',True),('PATCH',False)]:
                    if key=='offres':check_priority(payload)
                    bucket=d[key]; item=ident or payload.get('id') or secrets.token_hex(8)
                    if not isinstance(item,str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,140}',item):raise ValueError('Identifiant invalide.')
                    index=next((i for i,x in enumerate(bucket) if x['id']==item),None)
                    if method=='POST':
                        if index is not None:raise Problem('409 Conflict','Cet identifiant existe déjà.')
                        bucket.append({**payload,'id':item});action='Ajout · '+key
                    else:
                        if index is None:raise Problem('404 Not Found','Élément introuvable.')
                        bucket[index]={**bucket[index],**payload,'id':item};action='Modification · '+key
                else:raise Problem('405 Method Not Allowed','Utilise PUT pour importer, POST pour ajouter ou PATCH pour modifier.')
                event={'date':now(),'auteur':actor,'action':action,'id_cible':item}
                if key=='envois_cv': event.update(id_cible=offre_id,offre_id=offre_id,cv_id=cv_id,canal=canal)
                if method=='PATCH' and key=='offres':
                    if 'cv_prepare_id' in payload and payload['cv_prepare_id'] and not any(
                        c['id']==payload['cv_prepare_id'] for c in cvs):
                        raise Problem('404 Not Found','CV sélectionné introuvable.')
                    event['statut']=payload.get('statut_candidature')
                d['_historique_app']=[*audit,event];d['mis_a_jour_le']=event['date']
                dump=jsontext(d)
                if len(dump.encode())>LIMIT:raise Problem('413 Content Too Large','Le suivi dépasserait 5 Mio.')
                cx.execute('UPDATE state SET body=?,rev=? WHERE id=1',(dump,rev+1))
            return out('200 OK',d,extras=[('ETag',f'"{rev+1}"')])
        except Problem as x:return out(x.status,{'error':x.reason})
        except (ValueError,TypeError,UnicodeError,RecursionError):return out('400 Bad Request',{'error':'JSON invalide ou incompatible avec le suivi.'})
        except sqlite3.Error:return out('503 Service Unavailable',{'error':'Stockage temporairement indisponible.'})
    return app

class Server(ThreadingMixIn,WSGIServer): daemon_threads=True
class Quiet(WSGIRequestHandler):
    def log_message(self,format,*args):pass

if __name__=='__main__':
    os.umask(0o077)
    app=make_app(os.getenv('TRACKER_DB','./data/tracker.sqlite3'),os.environ['TRACKER_PASSWORD'],os.environ['TRACKER_API_TOKEN'],os.getenv('TRACKER_USER','owner'))
    with make_server('0.0.0.0',int(os.getenv('PORT','8080')),app,server_class=Server,handler_class=Quiet) as s:s.serve_forever()
