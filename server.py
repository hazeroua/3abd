"""Small single-owner application tracker."""
import base64, hashlib, hmac, json, os, re, secrets, sqlite3, threading
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from wsgiref.simple_server import make_server, WSGIServer, WSGIRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import unquote
ROOT=Path(__file__).parent
KEYS=('offres','contacts','messages','documents','journal')
LIMIT=5*1024*1024
def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def jsontext(d): return json.dumps(d,ensure_ascii=False,allow_nan=False)
def initial(): return dict(schema_version='1.0',mis_a_jour_le=None,_historique_app=[],**{k:[] for k in KEYS})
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
            ids.add(row['id'])
    return d

class Problem(Exception):
    def __init__(self,status,reason): self.status,self.reason=status,reason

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
            if parts[0]!='tracker' and parts[0] not in KEYS:raise Problem('404 Not Found','Ressource inconnue.')
            if len(parts)>2 or (parts[0]=='tracker' and len(parts)!=1):raise Problem('404 Not Found','Ressource inconnue.')
            key=parts[0]; ident=unquote(parts[1]) if len(parts)==2 else None
            if method=='GET':
                with connect() as cx: body,rev=cx.execute('SELECT body,rev FROM state WHERE id=1').fetchone()
                d=json.loads(body)
                if key=='tracker': result=d
                elif ident is None: result=d[key]
                else:
                    result=next((x for x in d[key] if x['id']==ident),None)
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
                if key=='tracker' and method=='PUT':
                    d=checked(payload); action='Import du suivi JSON'; item=None
                elif key in KEYS and (method,ident is None) in [('POST',True),('PATCH',False)]:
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
                if method=='PATCH' and key=='offres':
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
