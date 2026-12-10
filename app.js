'use strict';
const q=(s,p=document)=>p.querySelector(s);
const el=(tag,c,t)=>{const n=document.createElement(tag);if(c)n.className=c;if(t!=null)n.textContent=String(t);return n};
const fmt=v=>{if(!v)return '';const d=new Date(/^\d{4}-\d{2}-\d{2}$/.test(v)?v+'T12:00:00Z':v);return isNaN(d)?String(v):new Intl.DateTimeFormat('fr-FR',{dateStyle:'medium',...(String(v).includes('T')&&!String(v).endsWith('T12:00:00Z')?{timeStyle:'short'}:{})}).format(d)};
const arr=v=>Array.isArray(v)?v:[];
const labels={depot_confirme:'Envoyée',envoyee:'Envoyée',en_entretien:'Entretien',reponse_recue:'Réponse reçue',refusee:'Refusée',offre_recue:'Offre reçue',brouillon_en_attente_validation:'À valider',validee_bloquee_cgu_portail:'Bloquée',bloquee:'Bloquée',a_preparer:'À préparer',non_deposee:'Non déposée'};
const human=x=>labels[x]||(typeof x==='string'?x.replace(/_/g,' '):'');
const options=[['non_deposee','Non déposée'],['a_preparer','À préparer'],['brouillon_en_attente_validation','À valider'],['bloquee','Bloquée'],['depot_confirme','Envoyée'],['reponse_recue','Réponse reçue'],['en_entretien','Entretien'],['refusee','Refusée'],['offre_recue','Offre reçue']];
const state={d:null,etag:null,tab:'offers',open:null,busy:false};
function group(o){const s=String(o.statut_candidature||'');if(/entretien|refus|reponse|offre_recue/.test(s))return 'suivi';if(/envoy|depot_confirme|soumise/.test(s)&&!/non_|bloqu/.test(s))return 'envoyee';if(/brouillon|valid|prépar|prepar|bloqu/.test(s))return 'brouillon';return 'piste'}
function badge(o){return el('span','badge '+group(o),human(o.statut_candidature)||'Piste')}
function notice(s){const n=q('#notice');n.textContent=s;n.hidden=!s}
async function request(path='/tracker',body,method='GET'){
 const r=await fetch('/ui'+path,{method,headers:body?{'Content-Type':'application/json','If-Match':state.etag}:undefined,body:body?JSON.stringify(body):undefined,cache:'no-store'});
 const data=await r.json();if(!r.ok)throw Error(data.error||'La demande a échoué.');state.etag=r.headers.get('etag');return data;
}
async function load(silent=false){if(state.busy)return;state.busy=true;try{state.d=await request();render()}catch(e){if(!silent)notice(e.message)}finally{state.busy=false}}
async function mutate(path,body,method,msg){if(state.busy)return false;state.busy=true;try{state.d=await request(path,body,method);render();notice(msg);return true}catch(e){notice(e.message);const n=q('#modal-error');if(n)n.textContent=e.message;return false}finally{state.busy=false}}
function render(){
 const offers=state.d.offres;
 q('#updated').textContent=state.d.mis_a_jour_le?'Mis à jour le '+fmt(state.d.mis_a_jour_le):'Importe ton suivi JSON pour commencer.';
 const stats=q('#stats');stats.replaceChildren();
 for(const [text,n] of [['Offres suivies',offers.length],['En préparation',offers.filter(o=>group(o)==='brouillon').length],['Dépôts confirmés',offers.filter(o=>group(o)==='envoyee'||o.date_depot).length],['Actions consignées',state.d.journal.length+arr(state.d._historique_app).length]]){
  const card=el('div','stat');card.append(el('strong','',n),el('span','',text));stats.append(card)
 }
 renderOffers();renderHistory();
}
function renderOffers(){
 if(!state.d)return;const node=q('#offers');node.replaceChildren();
 const term=q('#search').value.toLocaleLowerCase().trim(),stat=q('#filter').value;
 const found=state.d.offres.filter(o=>(!stat||group(o)===stat)&&(!term||[o.entreprise,o.poste,o.lieu,o.pertinence].join(' ').toLocaleLowerCase().includes(term)));
 const order={'envoyee':0,'suivi':1,'brouillon':2,'piste':3};
 found.sort((a,b)=>order[group(a)]-order[group(b)]||String(b.date_depot||b.derniere_verification||b.date_reperage||'').localeCompare(String(a.date_depot||a.derniere_verification||a.date_reperage||'')));
 if(!found.length){node.append(el('div','empty',state.d.offres.length?'Aucune offre ne correspond à ces filtres.':'Pas encore d’offre. Importe le JSON existant ou ajoute une première offre.'));return}
 for(const o of found){const c=el('article','card');c.append(badge(o),el('h2','',o.entreprise||'Entreprise non renseignée'),el('h3','',o.poste||'Poste non renseigné'));
 const m=[o.lieu,o.contrat,human(o.type_employeur)].filter(Boolean).join(' · ');if(m)c.append(el('p','meta',m));
 if(o.date_depot)c.append(el('p','meta','Dépôt confirmé le '+fmt(o.date_depot)));
 if(o.pertinence)c.append(el('p','',o.pertinence));
 const b=el('button','','Ouvrir le dossier');b.onclick=()=>openOffer(o.id);c.append(b);node.append(c)}
}
function link(text,url){
 if(typeof url!=='string')return null;try{const u=new URL(url);if(!['http:','https:'].includes(u.protocol))return null;
 const a=el('a','',text||u.hostname);a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';return a}catch{return null}
}
function actionRow(e,siteLabel=''){
 const a=el('article','timeline');a.append(el('h3','',[siteLabel,e.action||human(e.type)||'Action'].filter(Boolean).join(' · ')));
 a.append(el('small','',[fmt(e.date),e.auteur==='dot'?'Dot (API)':e.auteur==='owner'?'Toi (interface)':e.auteur,human(e.canal),human(e.statut)].filter(Boolean).join(' · ')));
 if(arr(e.etapes).length){const list=el('ul');for(const line of e.etapes)list.append(el('li','',typeof line==='string'?line:JSON.stringify(line)));a.append(list)}
 if(e.preuve){const v=e.preuve;const proof=el('p');proof.append(el('strong','','Preuve : '),el('span','',typeof v==='string'?v:[v.texte,v.detail,v.reference].filter(Boolean).join(' ')||JSON.stringify(v)));a.append(proof);
 const p=link('Ouvrir la confirmation',v.url_suivi||v.url);if(p)a.append(p)}
 const l=link('Voir le canal utilisé',e.url);if(l)a.append(el('br'),l);return a;
}
function journal(id=null){const d=state.d;return [...d.journal.filter(x=>!id||x.offre_id===id),...arr(d._historique_app).filter(x=>!id||x.id_cible===id)].sort((a,b)=>String(b.date||'').localeCompare(String(a.date||'')))}
function renderHistory(){const n=q('#history');n.replaceChildren(el('h2','','Historique des actions'));
 const names=new Map(state.d.offres.map(o=>[o.id,o.entreprise]));
 const rows=journal();if(!rows.length)n.append(el('p','empty','Aucune action enregistrée.'));
 for(const e of rows)n.append(actionRow(e,names.get(e.offre_id||e.id_cible)))}
function section(n,title){const s=el('section');s.append(el('h3','',title));n.append(s);return s}
function detailBlock(title,text){const d=el('details');d.append(el('summary','',title),el('pre','',text));return d}
function openOffer(id){
 const o=state.d.offres.find(o=>o.id===id);if(!o)return;state.open=id;const d=q('#detail');d.replaceChildren(badge(o),el('h2','',o.entreprise),el('p','',o.poste));
 const reason=section(d,'Pourquoi cette offre');reason.append(el('p','',o.pertinence||'Pas encore de résumé.'));
 if(o.salaire_affiche_eur_brut_annuel){const m=o.salaire_affiche_eur_brut_annuel;reason.append(el('p','subtle','Salaire affiché : '+[m.min,m.max].filter(Number.isFinite).map(n=>n.toLocaleString('fr-FR')+' €').join(' à ')+' brut/an'))}
 if(o.prochaine_etape){const n=section(d,'Prochaine étape');n.append(el('p','',o.prochaine_etape))}
 const links=section(d,'Liens');let count=0;for(const item of arr(o.liens)){const a=link([human(item.type),human(item.canal)].filter(Boolean).join(' · '),item.url);if(a){links.append(el('p'));links.lastChild.append(a);count++}}
 if(!count)links.append(el('p','subtle','Aucun lien enregistré.'));
 const msgs=section(d,'Messages : brouillons et envois');
 const ms=state.d.messages.filter(m=>m.offre_id===id);if(!ms.length)msgs.append(el('p','subtle','Aucun message enregistré.'));
 for(const m of ms){const s=[m.objet||human(m.canal),m.version?'V'+m.version:'',human(m.statut),fmt(m.envoye_le)].filter(Boolean).join(' · ');msgs.append(detailBlock(s,[m.destinataire?'Destinataire : '+m.destinataire:'',m.texte].filter(Boolean).join('\n\n')))}
 const ids=new Set(ms.flatMap(m=>arr(m.pieces_jointes).map(x=>typeof x==='string'?x:x?.id)));
 const docs=section(d,'Documents');
 const ds=state.d.documents.filter(x=>x.offre_id===id||ids.has(x.id));
 if(!ds.length)docs.append(el('p','subtle','Aucun document enregistré.'));
 for(const x of ds)docs.append(el('p','',[x.nom_fichier||x.description,x.version?'V'+x.version:'',human(x.statut)].filter(Boolean).join(' · ')));
 const contacts=state.d.contacts.filter(x=>x.offre_id===id||arr(x.offres_ids).includes(id)||x.entreprise===o.entreprise);
 if(contacts.length){const cs=section(d,'Contacts');for(const x of contacts)cs.append(el('p','',[x.nom||x.nom_complet||x.id,x.fonction,x.email].filter(Boolean).join(' · ')))}
 const h=section(d,'Historique du dossier');const rows=journal(id);if(!rows.length)h.append(el('p','subtle','Aucune action enregistrée.'));for(const e of rows)h.append(actionRow(e));
 const p=section(d,'Gérer ce dossier');const row=el('div','row');const b=el('button','','Modifier l’offre');b.onclick=()=>editOffer(o);const j=el('button','','Ajouter une action');j.onclick=()=>editAction(o);row.append(b,j);p.append(row);showModal();
}
function showModal(){if(!q('#modal').open)q('#modal').showModal();q('#modal').scrollTop=0}
function field(name,type,value='',wide=false){
 const l=el('label',wide?'wide':'',name);const control=el(type==='textarea'?'textarea':type==='select'?'select':'input');if(type!=='textarea'&&type!=='select')control.type=type;if(type!=='select')control.value=value||'';l.append(control);return [l,control];
}
function editOffer(o=null){
 const d=q('#detail');d.replaceChildren(el('h2','',o?'Modifier l’offre':'Nouvelle offre'));
 const fr=el('form','form-grid');
 const specs=[['entreprise','Entreprise','text'],['poste','Poste','text'],['lieu','Lieu','text'],['contrat','Contrat','text'],['pertinence','Pourquoi cette offre','textarea'],['prochaine_etape','Prochaine étape','textarea'],['url','Lien de l’annonce','url'],['statut_candidature','Statut','select']];
 const inputs={};
 for(const [key,name,type] of specs){const original=key==='url'?arr(o?.liens).find(x=>x.type==='annonce')?.url:o?.[key];const [l,v]=field(name,type,original,type==='textarea'||type==='url');fr.append(l);inputs[key]=v;if(key==='entreprise'||key==='poste')v.required=true;
 if(type==='select'){const vals=original&&!options.some(x=>x[0]===original)?[...options,[original,human(original)]]:options;for(const [k,t] of vals){const op=el('option','',t);op.value=k;v.append(op)}v.value=original||'non_deposee'}}
 const save=el('button','primary wide','Enregistrer');const error=el('p','wide');error.id='modal-error';error.setAttribute('role','alert');fr.append(save,error);d.append(fr);
 fr.onsubmit=async ev=>{ev.preventDefault();save.disabled=true;const data=Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value.trim()]));const url=data.url;delete data.url;
 data.liens=[...arr(o?.liens).filter(x=>x.type!=='annonce'),...(url?[{type:'annonce',url}]:[])];
 if(!o)data.date_reperage=new Date().toISOString().slice(0,10);
 if(await mutate(o?'/offres/'+encodeURIComponent(o.id):'/offres',data,o?'PATCH':'POST','Offre enregistrée.')){q('#modal').close()}else save.disabled=false};showModal();
}
function editAction(o){
 const d=q('#detail');d.replaceChildren(el('h2','','Ajouter une action'));
 const fr=el('form','form-grid');const [l,t]=field('Action effectuée','text','',true);t.required=true;
 const [lc,c]=field('Canal','text');const [ls,s]=field('Statut de l’action','text');const [le,e]=field('Détails (une étape par ligne)','textarea','',true);
 const [lu,u]=field('Lien ou preuve','url','',true);const save=el('button','primary wide','Consigner');const err=el('p','wide');err.id='modal-error';err.setAttribute('role','alert');
 fr.append(l,lc,ls,le,lu,save,err);d.append(fr);fr.onsubmit=async ev=>{ev.preventDefault();save.disabled=true;const data={offre_id:o.id,type:t.value.trim(),date:new Date().toISOString(),canal:c.value.trim(),statut:s.value.trim(),etapes:e.value.split('\n').map(x=>x.trim()).filter(Boolean),url:u.value.trim()||null,auteur:'owner'};
 if(await mutate('/journal',data,'POST','Action enregistrée.'))openOffer(o.id);else save.disabled=false};showModal();
}
function tab(name){state.tab=name;q('#offres-tab').setAttribute('aria-pressed',String(name==='offers'));q('#history-tab').setAttribute('aria-pressed',String(name==='history'));q('#offers-view').hidden=name!=='offers';q('#history').hidden=name!=='history'}
q('#offres-tab').onclick=()=>tab('offers');q('#history-tab').onclick=()=>tab('history');q('#reload').onclick=()=>load();q('#search').oninput=renderOffers;q('#filter').onchange=renderOffers;q('#new').onclick=()=>state.d&&editOffer();q('#close').onclick=()=>q('#modal').close();q('#modal').onclose=()=>{state.open=null};
q('#import').onclick=()=>q('#file').click();q('#file').onchange=async e=>{const f=e.target.files[0];e.target.value='';if(!f||!state.d)return;
 if(f.size>5*1024*1024){notice('Fichier trop volumineux (5 Mio max).');return}
 try{const d=JSON.parse(await f.text());if(!Array.isArray(d.offres))throw Error('Le fichier doit contenir la liste « offres ».');
 if(state.d.offres.length&&!confirm('Cet import remplace les données actuelles. Exporte une copie avant si tu veux les conserver. Continuer ?'))return;
 await mutate('/tracker',d,'PUT','Suivi importé.')}catch(e){notice(e.message)}};
q('#export').onclick=()=>{if(!state.d)return;const b=new Blob([JSON.stringify(state.d,null,2)+'\n'],{type:'application/json'});const u=URL.createObjectURL(b),a=el('a');a.href=u;a.download='suivi_candidatures.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),5000)};
load();setInterval(()=>{if(!document.hidden&&!q('#modal').open)load(true)},20000);
