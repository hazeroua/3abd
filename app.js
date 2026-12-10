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
const priorityLabels={P1:'À préparer d’abord',P2:'À creuser'};
const priorityOf=o=>o.priorite==='P1'||o.priorite==='P2'?o.priorite:null;
const scoreOf=o=>Number.isInteger(o.note_sur_10)&&o.note_sur_10>=0&&o.note_sur_10<=10?o.note_sur_10:null;
const priorityRank=o=>priorityOf(o)==='P1'?0:priorityOf(o)==='P2'?1:2;
function offerBadges(o){
 const row=el('div','offer-badges'),p=priorityOf(o),score=scoreOf(o);
 if(p)row.append(el('span','badge priority-'+p.toLowerCase(),p+' · '+priorityLabels[p]));
 if(score!==null)row.append(el('span','badge priority-score',score+'/10'));
 row.append(badge(o));return row;
}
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
 renderOffers();renderCVs();renderHistory();
}
function renderOffers(){
 if(!state.d)return;const node=q('#offers');node.replaceChildren();
 const term=q('#search').value.toLocaleLowerCase().trim(),stat=q('#filter').value,prio=q('#priority-filter').value;
 const found=state.d.offres.filter(o=>(!stat||group(o)===stat)&&(!prio||(priorityOf(o)||'none')===prio)&&(!term||[o.entreprise,o.poste,o.lieu,o.pertinence].join(' ').toLocaleLowerCase().includes(term)));
 const order={'envoyee':0,'suivi':1,'brouillon':2,'piste':3};
 found.sort((a,b)=>priorityRank(a)-priorityRank(b)||((scoreOf(b)??-1)-(scoreOf(a)??-1))||order[group(a)]-order[group(b)]||String(b.date_depot||b.derniere_verification||b.date_reperage||'').localeCompare(String(a.date_depot||a.derniere_verification||a.date_reperage||'')));
 if(!found.length){node.append(el('div','empty',state.d.offres.length?'Aucune offre ne correspond à ces filtres.':'Pas encore d’offre. Importe le JSON existant ou ajoute une première offre.'));return}
 for(const o of found){const c=el('article','card');c.append(offerBadges(o),el('h2','',o.entreprise||'Entreprise non renseignée'),el('h3','',o.poste||'Poste non renseigné'));
 const m=[o.lieu,o.contrat,human(o.type_employeur)].filter(Boolean).join(' · ');if(m)c.append(el('p','meta',m));
 const sent=arr(state.d.envois_cv).filter(x=>x.offre_id===o.id);
 if(sent.length)c.append(el('p','meta',sent.length+' '+(sent.length===1?'CV envoyé':'envois de CV')));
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
 const o=state.d.offres.find(o=>o.id===id);if(!o)return;state.open=id;const d=q('#detail');d.replaceChildren(offerBadges(o),el('h2','',o.entreprise),el('p','',o.poste));
 offerTasks(d,o);
 offerBrief(d,o);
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
 offerCVs(d,o);
 const contacts=state.d.contacts.filter(x=>x.offre_id===id||arr(x.offres_ids).includes(id)||x.entreprise===o.entreprise);
 if(contacts.length){const cs=section(d,'Contacts');for(const x of contacts)cs.append(el('p','',[x.nom||x.nom_complet||x.id,x.fonction,x.email].filter(Boolean).join(' · ')))}
 const h=section(d,'Historique du dossier');const rows=journal(id);if(!rows.length)h.append(el('p','subtle','Aucune action enregistrée.'));for(const e of rows)h.append(actionRow(e));
 const p=section(d,'Gérer ce dossier');const row=el('div','row');const b=el('button','','Modifier l’offre');b.onclick=()=>editOffer(o);const j=el('button','','Consigner une action passée');j.onclick=()=>editAction(o);row.append(b,j);p.append(row);showModal();
}
const briefFields=[
 ['resume','Le poste en 30 secondes','textarea'],
 ['missions','Missions et stack','textarea'],
 ['profil','Les expériences à mettre en avant','textarea'],
 ['pitch','Mon pitch pour l’appel','textarea'],
 ['questions','Questions à poser et points à confirmer','textarea'],
 ['source_url','Lien source','url']
];
function offerBrief(parent,o){
 const sec=section(parent,'Fiche pour l’appel');const brief=o.fiche_appel;
 if(!brief?.resume)sec.append(el('p','subtle','Fiche pas encore préparée.'));
 else{
  for(const [key,label] of briefFields)if(key!=='source_url'&&brief[key]){
   const area=el('div','cv-send');area.append(el('strong','',label),el('p','cv-description',brief[key]));sec.append(area);
  }
  const source=link('Ouvrir l’annonce source',brief.source_url);if(source)sec.append(source);
  if(brief.verifie_le)sec.append(el('p','subtle','Source consultée : '+fmt(brief.verifie_le)));
 }
 const b=el('button','quiet',brief?.resume?'Modifier la fiche':'Préparer la fiche');b.onclick=()=>editBrief(o);sec.append(b);
}
function editBrief(o){
 const d=q('#detail');d.replaceChildren(el('h2','','Fiche pour l’appel'));const form=el('form','form-grid');
 const brief=o.fiche_appel||{},inputs={};
 for(const [key,label,type] of briefFields){const [l,v]=field(label,type,brief[key]||'',true);v.maxLength=2200;inputs[key]=v;form.append(l)}
 inputs.resume.required=true;
 const b=el('button','primary wide','Enregistrer la fiche');form.append(b,modalError());d.append(form);
 form.onsubmit=async ev=>{ev.preventDefault();b.disabled=true;const data=Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value.trim()]));
 if(data.source_url===brief.source_url&&brief.verifie_le)data.verifie_le=brief.verifie_le;
 if(await mutate('/offres/'+encodeURIComponent(o.id),{fiche_appel:data},'PATCH','Fiche enregistrée.'))openOffer(o.id);else b.disabled=false;
 };showModal();
}
function showModal(){if(!q('#modal').open)q('#modal').showModal();q('#modal').scrollTop=0}
function field(name,type,value='',wide=false){
 const l=el('label',wide?'wide':'',name);const control=el(type==='textarea'?'textarea':type==='select'?'select':'input');if(type!=='textarea'&&type!=='select')control.type=type;if(type!=='select')control.value=value??'';l.append(control);return [l,control];
}
function editOffer(o=null){
 const d=q('#detail');d.replaceChildren(el('h2','',o?'Modifier l’offre':'Nouvelle offre'));
 const fr=el('form','form-grid');
 const specs=[['entreprise','Entreprise','text'],['poste','Poste','text'],['lieu','Lieu','text'],['contrat','Contrat','text'],['pertinence','Pourquoi cette offre','textarea'],['prochaine_etape','Prochaine étape','textarea'],['url','Lien de l’annonce','url'],['statut_candidature','Statut','select']];
 const inputs={};
 for(const [key,name,type] of specs){const original=key==='url'?arr(o?.liens).find(x=>x.type==='annonce')?.url:o?.[key];const [l,v]=field(name,type,original,type==='textarea'||type==='url');fr.append(l);inputs[key]=v;if(key==='entreprise'||key==='poste')v.required=true;
 if(type==='select'){const vals=original&&!options.some(x=>x[0]===original)?[...options,[original,human(original)]]:options;for(const [k,t] of vals){const op=el('option','',t);op.value=k;v.append(op)}v.value=original||'non_deposee'}}
 const [lp,priorite]=field('Priorité','select');
 for(const [key,text] of [['','Non classée'],...Object.entries(priorityLabels).map(([k,v])=>[k,k+' · '+v])]){
  const option=el('option','',text);option.value=key;priorite.append(option)
 }
 priorite.value=(o&&priorityOf(o))||'';
 const [ln,note]=field('Note sur 10','number',o?scoreOf(o):null);
 note.min='0';note.max='10';note.step='1';
 fr.append(lp,ln);
 const save=el('button','primary wide','Enregistrer');const error=el('p','wide');error.id='modal-error';error.setAttribute('role','alert');fr.append(save,error);d.append(fr);
 fr.onsubmit=async ev=>{ev.preventDefault();save.disabled=true;const data=Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value.trim()]));const url=data.url;delete data.url;
 data.priorite=priorite.value||null;data.note_sur_10=note.value===''?null:note.valueAsNumber;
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
const cvName=c=>c?c.titre+' · V'+c.version:'CV non identifié';
function cvLink(cv){
 const a=el('a','','Télécharger le PDF');a.href='/ui/cvs/'+encodeURIComponent(cv.id)+'/pdf';a.download=cv.nom_fichier;return a;
}
function renderCVs(){
 const zone=q('#cv-library');zone.replaceChildren();
 const header=el('div','cv-heading');const text=el('div');text.append(el('h2','','Bibliothèque de CV'),el('p','subtle','Un seul PDF par version. Les envois sont liés au fichier exact.'));
 const add=el('button','primary','Ajouter une version');add.onclick=()=>editCV();header.append(text,add);zone.append(header);
 const cvs=arr(state.d.cvs),sends=arr(state.d.envois_cv),families=new Map();
 for(const cv of cvs){if(!families.has(cv.famille))families.set(cv.famille,[]);families.get(cv.famille).push(cv)}
 if(!families.size){zone.append(el('p','empty','Aucun CV. Ajoute un PDF pour créer la première version.'));return}
 for(const [family,versions] of [...families.entries()].sort((a,b)=>a[0].localeCompare(b[0],'fr'))){
  const block=el('section','cv-family');block.append(el('h3','',family));
  for(const cv of versions.sort((a,b)=>b.version-a.version)){
   const card=el('article','card cv-card');const related=sends.filter(r=>r.cv_id===cv.id);
   card.append(el('span','badge '+(related.length?'envoyee':'piste'),related.length?related.length+' '+(related.length===1?'envoi confirmé':'envois confirmés'):'Prêt · aucun envoi'),el('h3','',cvName(cv)),el('p','cv-description',cv.description),el('p','subtle',cv.nom_fichier));
   const b=el('button','quiet','Modifier la description');b.onclick=()=>editCV(cv);const row=el('div','row');row.append(cvLink(cv),b);card.append(row);
   for(const r of related.sort((a,b)=>String(b.date).localeCompare(a.date))){
    const line=el('div','cv-send');line.append(el('strong','',[r.entreprise,r.poste].filter(Boolean).join(' · ')||'Offre'),el('small','subtle',[fmt(r.date),r.canal,r.auteur==='dot'?'Dot':'Toi'].filter(Boolean).join(' · ')));
    if(r.preuve)line.append(el('p','subtle',r.preuve));
    if(state.d.offres.some(o=>o.id===r.offre_id)){const l=el('button','quiet','Voir le dossier');l.onclick=()=>openOffer(r.offre_id);line.append(l)}
    card.append(line);
   }
   block.append(card);
  }
  zone.append(block);
 }
}
function offerCVs(parent,o){
 const cvsec=section(parent,'CV de cette offre');const cvs=arr(state.d.cvs),sends=arr(state.d.envois_cv).filter(e=>e.offre_id===o.id);
 if(!cvs.length)cvsec.append(el('p','subtle','Aucune version disponible dans la bibliothèque.'));
 const ready=cvs.find(c=>c.id===o.cv_prepare_id);
 if(ready){const a=el('p','','CV préparé : '+cvName(ready)+' · ');a.append(cvLink(ready));cvsec.append(a)}
 if(!sends.length)cvsec.append(el('p','subtle','Aucun envoi de CV enregistré.'));
 for(const e of sends.sort((a,b)=>String(b.date).localeCompare(a.date))){
  const cv=cvs.find(c=>c.id===e.cv_id);const p=el('p','','Envoyé : '+cvName(cv)+' · '+fmt(e.date)+' · '+e.canal);
  if(cv)p.append(' · ',cvLink(cv));cvsec.append(p);
 }
 const row=el('div','row');
 if(cvs.length){const a=el('button','quiet','Choisir un CV existant');a.onclick=()=>offerCVForm(o,false);const b=el('button','quiet','Consigner un envoi déjà fait');b.onclick=()=>offerCVForm(o,true);row.append(a,b)}
 const add=el('button','quiet','Ajouter un nouveau CV');add.onclick=()=>editCV(null,o);row.append(add);cvsec.append(row);
}
function pickCV(label,chosen){
 const [l,v]=field(label,'select','',true);const blank=el('option','','Sélectionner un CV');blank.value='';v.append(blank);v.required=true;
 for(const cv of [...arr(state.d.cvs)].sort((a,b)=>a.famille.localeCompare(b.famille)||b.version-a.version)){
  const opt=el('option','',cv.famille+' · '+cvName(cv));opt.value=cv.id;v.append(opt)
 }v.value=chosen||'';return[l,v];
}
function modalError(){const n=el('p','wide');n.id='modal-error';n.setAttribute('role','alert');return n}
function editCV(cv=null,o=null){
 const d=q('#detail');d.replaceChildren(el('h2','',cv?'Modifier la description':'Ajouter une version de CV'));
 const fr=el('form','form-grid');
 const [lf,f]=field('Famille de CV','text',cv?.famille,true);
 const [ln,n]=field('Titre de cette version','text',cv?.titre,true);
 const [ld,desc]=field('Description : profil ciblé, points forts et ce qui distingue cette version','textarea',cv?.description,true);
 f.required=n.required=desc.required=true; f.maxLength=100;n.maxLength=140;desc.maxLength=1400;
 if(!cv){
  const families=el('datalist');families.id='cv-families';for(const family of new Set(arr(state.d.cvs).map(x=>x.famille))){const opt=el('option');opt.value=family;families.append(opt)} f.setAttribute('list',families.id);fr.append(families,lf)
 }
 const [lp,pdf]=field('PDF (3 Mio max)','file','',true);pdf.accept='application/pdf,.pdf';pdf.required=!cv;
 fr.append(ln,ld);if(!cv)fr.append(lp);
 const b=el('button','primary wide',cv?'Enregistrer':'Ajouter le CV');const err=modalError();fr.append(b,err);d.append(fr);
 fr.onsubmit=async ev=>{ev.preventDefault();b.disabled=true;try{
  const data={titre:n.value.trim(),description:desc.value.trim()};
  if(!cv){
   const file=pdf.files[0];if(!file||file.size>3*1024*1024)throw Error('Choisis un PDF de 3 Mio maximum.');
   const raw=new Uint8Array(await file.arrayBuffer());let ascii='';for(let i=0;i<raw.length;i+=32768)ascii+=String.fromCharCode(...raw.subarray(i,i+32768));
   data.famille=f.value.trim();data.nom_fichier=file.name;data.pdf_base64=btoa(ascii);
   const id=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',raw)),x=>x.toString(16).padStart(2,'0')).join('');
   if(await mutate('/cvs',data,'POST','CV disponible dans la bibliothèque.')){
    if(o&&await mutate('/offres/'+encodeURIComponent(o.id),{cv_prepare_id:id},'PATCH','CV préparé pour cette offre.'))openOffer(o.id);
    else if(!o){q('#modal').close();tab('cv')}
   }
  }else if(await mutate('/cvs/'+encodeURIComponent(cv.id),data,'PATCH','Description enregistrée.'))q('#modal').close();
 }catch(e){err.textContent=e.message}finally{b.disabled=false}};showModal();
}
function offerCVForm(o,sent){
 const d=q('#detail');d.replaceChildren(el('h2','',sent?'Consigner un CV déjà envoyé':'Choisir un CV pour cette offre'));
 const fr=el('form','form-grid');const [l,v]=pickCV('Version exacte',o.cv_prepare_id);fr.append(l);
 const [lc,c]=field('Canal utilisé','text');const [ls,s]=field('Date d’envoi','date',new Date().toISOString().slice(0,10));const [lp,p]=field('Confirmation ou référence','textarea','',true);
 c.required=s.required=sent;c.maxLength=100;p.maxLength=1200;
 if(sent)fr.append(lc,ls,lp);
 const b=el('button','primary wide','Enregistrer');fr.append(b,modalError());d.append(fr);
 fr.onsubmit=async ev=>{ev.preventDefault();b.disabled=true;
 const ok=sent?await mutate('/envois_cv',{offre_id:o.id,cv_id:v.value,canal:c.value.trim(),date:s.value,preuve:p.value.trim()},'POST','Envoi enregistré.')
 :await mutate('/offres/'+encodeURIComponent(o.id),{cv_prepare_id:v.value},'PATCH','CV préparé.');
 if(ok)openOffer(o.id);else b.disabled=false};showModal();
}
function tab(name){
 const views={offers:['#offres-tab','#offers-view'],cv:['#cv-tab','#cv-library'],
  history:['#history-tab','#history'],ai:['#ai-tab','#ai-profile']};
 state.tab=name;
 for(const [key,[button,section]] of Object.entries(views)){
  q(button).setAttribute('aria-pressed',String(key===name));q(section).hidden=key!==name;
 }
 if(name==='ai'){if(!ai.dirty)loadAi();q('#ai-title').focus()}
}
q('#offres-tab').onclick=()=>tab('offers');q('#cv-tab').onclick=()=>tab('cv');q('#history-tab').onclick=()=>tab('history');q('#reload').onclick=()=>load();q('#search').oninput=renderOffers;q('#filter').onchange=renderOffers;q('#priority-filter').onchange=renderOffers;q('#new').onclick=()=>state.d&&editOffer();q('#close').onclick=()=>q('#modal').close();q('#modal').onclose=()=>{state.open=null};
q('#import').onclick=()=>q('#file').click();q('#file').onchange=async e=>{const f=e.target.files[0];e.target.value='';if(!f||!state.d)return;
 if(f.size>5*1024*1024){notice('Fichier trop volumineux (5 Mio max).');return}
 try{const d=JSON.parse(await f.text());if(!Array.isArray(d.offres))throw Error('Le fichier doit contenir la liste « offres ».');
 if(state.d.offres.length&&!confirm('Cet import remplace les données actuelles. Exporte une copie avant si tu veux les conserver. Continuer ?'))return;
 await mutate('/tracker',d,'PUT','Suivi importé.')}catch(e){notice(e.message)}};
q('#export').onclick=()=>{if(!state.d)return;const b=new Blob([JSON.stringify(state.d,null,2)+'\n'],{type:'application/json'});const u=URL.createObjectURL(b),a=el('a');a.href=u;a.download='suivi_candidatures.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),5000)};
const dotLabels={
 recherche:'Recherche en cours',preparation:'Préparation en cours',formulaire:'Formulaire en cours',
 attente:'En attente',termine:'Travail terminé',pause:'En pause'
};
const activeDot=new Set(['recherche','preparation','formulaire']);
let feedBusy=false,taskBusy=false,lastDot=null,lastDrawnDot='',lastDrawnTasks=null,taskRows=[],taskVersion=0;
function showDot(){
 const s=lastDot, n=q('#dot-activity');
 const stamp=Date.parse(s?.updated_at);
 const stale=activeDot.has(s?.etat)&&(!Number.isFinite(stamp)||Date.now()-stamp>30*60*1000);
 const upcoming=Date.parse(s?.reprise_le)>Date.now();
 const signature=JSON.stringify([s,stale,upcoming]);if(signature===lastDrawnDot)return;
 lastDrawnDot=signature;
 if(!s||!dotLabels[s.etat]){n.replaceChildren(el('p','dot-message','Aucune mise à jour pour le moment.'));return}
 const live=activeDot.has(s.etat)&&!stale;
 const badge=el('span','dot-badge'+(live?' dot-live':s.etat==='attente'?' dot-awaiting':''),
  stale?'Activité non confirmée':dotLabels[s.etat]);
 const meta=el('p','subtle dot-meta',Number.isFinite(stamp)?'Mis à jour le '+fmt(s.updated_at):'');
 n.replaceChildren(badge,el('p','dot-message',(stale?'Dernière activité signalée : ':'')+s.message),meta);
 if(upcoming)n.append(el('p','subtle dot-meta','Reprise prévue le '+fmt(s.reprise_le)));
}
async function dotFeed(path,opts){
 const r=await fetch('/ui/'+path,{cache:'no-store',...opts});
 const data=await r.json();if(!r.ok)throw Error(data?.error||'Mise à jour indisponible.');
 return data;
}
function renderDotTasks(){
 const signature=JSON.stringify(taskRows);if(lastDrawnTasks===signature)return;
 lastDrawnTasks=signature;
 const open=taskRows.filter(t=>!t.done),done=taskRows.filter(t=>t.done);
 const count=q('#dot-task-count'), list=q('#dot-tasks'), doneList=q('#dot-completed-list');
 count.textContent=open.length?open.length+' '+(open.length===1?'action en attente':'actions en attente'):'Aucune action en attente.';
 list.replaceChildren(...open.map(t=>taskRow(t,false)));
 doneList.replaceChildren(...done.map(t=>taskRow(t,true)));
 q('#dot-tasks-done').hidden=!done.length;
 renderOfferTaskList();
}
function offerTasks(parent,offer){
 const panel=section(parent,'Actions à faire sur ce dossier');panel.className='dossier-tasks';
 const add=el('button','primary','Ajouter une action');add.type='button';add.onclick=()=>editOfferTask(offer);
 const list=el('ul','dot-task-list');list.id='dossier-task-list';
 const divide=el('details','dossier-completed');divide.id='dossier-tasks-done';divide.append(el('summary','','Actions terminées'));
 const done=el('ul','dot-task-list');done.id='dossier-completed-list';divide.append(done);
 const empty=el('p','subtle');empty.id='dossier-task-empty';
 const error=el('p','subtle');error.id='dossier-task-error';error.setAttribute('role','status');error.hidden=true;
 panel.append(add,empty,list,divide,error);renderOfferTaskList();refreshDot();
}
function renderOfferTaskList(){
 const list=q('#dossier-task-list');if(!list||!state.open)return;
 const related=taskRows.filter(t=>t.offre_id===state.open),done=related.filter(t=>t.done),open=related.filter(t=>!t.done);
 const signature=JSON.stringify(related);if(list.dataset.signature===signature)return;list.dataset.signature=signature;
 list.replaceChildren(...open.map(t=>taskRow(t,false,true)));
 q('#dossier-completed-list').replaceChildren(...done.map(t=>taskRow(t,true,true)));
 q('#dossier-tasks-done').hidden=!done.length;
 q('#dossier-task-empty').textContent=open.length?'':'Aucune action en attente sur ce dossier.';
}
function editOfferTask(offer,task=null){
 const d=q('#detail'), title=el('h2','',task?'Modifier une action':'Ajouter une action');
 const fr=el('form','form-grid');
 const [lt,t]=field('Titre','text',task?.title,true);t.required=true;t.maxLength=120;
 const [ln,n]=field('Ce qu’il faut faire','textarea',task?.instruction,true);n.required=true;n.maxLength=500;
 const row=el('div','row wide'), save=el('button','primary','Enregistrer'),cancel=el('button','quiet','Annuler');
 cancel.type='button';cancel.onclick=()=>openOffer(offer.id);
 const err=modalError();row.append(save,cancel);fr.append(lt,ln,row,err);
 d.replaceChildren(title,el('p','subtle',offer.entreprise+' · '+offer.poste),fr);showModal();t.focus();
 fr.onsubmit=async ev=>{
  ev.preventDefault();if(taskBusy)return;
  const data={title:t.value.trim(),instruction:n.value.trim()};
  if(!data.title||!data.instruction){err.textContent='Renseigne un titre et ce qu’il faut faire.';return;}
  if(!task)data.offre_id=offer.id;
  taskBusy=true;taskVersion++;save.disabled=true;err.textContent='';
  try{
   const updated=await dotFeed(task?'dot-tasks/'+encodeURIComponent(task.id):'dot-tasks',{method:task?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
   taskRows=[updated,...taskRows.filter(x=>x.id!==updated.id)];renderDotTasks();
   if(q('#modal').open&&d.contains(fr))openOffer(offer.id);
  }catch(e){err.textContent=e.message||'Impossible d’enregistrer cette action.'}
  finally{taskVersion++;taskBusy=false;save.disabled=false}
 };
}
function taskRow(task,done,inDossier=false){
 const item=el('li','dot-task');
 const copy=el('div','dot-task-copy');copy.append(el('h3','',task.title),el('p','',task.instruction),el('small','subtle',task.auteur==='owner'?'Ajoutée par toi':'Ajoutée par Dot'));
 const a=link('Ouvrir le lien',task.url);
 if(a){const u=new URL(a.href);if(u.protocol==='https:'&&!u.username&&!u.password)copy.append(a);}
 if(!inDossier&&task.offre_id&&arr(state.d?.offres).some(o=>o.id===task.offre_id)){
  const dossier=el('button','quiet dot-dossier','Voir le dossier');
  dossier.type='button';dossier.onclick=()=>openOffer(task.offre_id);copy.append(dossier);
 }
 const btn=el('button',done?'quiet':'primary',done?'Rouvrir':'Fait');
 btn.type='button';btn.setAttribute('aria-label',(done?'Rouvrir : ':'Marquer comme fait : ')+task.title);
 btn.onclick=async()=>{
  if(taskBusy)return;taskBusy=true;taskVersion++;btn.disabled=true;
  const error=q(inDossier?'#dossier-task-error':'#dot-task-error');error.hidden=true;
  try{
   const updated=await dotFeed('dot-tasks/'+encodeURIComponent(task.id),{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({done:!done})});
   taskRows=taskRows.map(t=>t.id===updated.id?updated:t);renderDotTasks();
  }catch(e){error.textContent='Impossible de mettre cette action à jour. Réessaie.';error.hidden=false}
  finally{taskVersion++;taskBusy=false;btn.disabled=false}
 };
 const actions=el('div','dot-task-buttons');actions.append(btn);
 if(inDossier&&task.auteur==='owner'){
  const edit=el('button','quiet','Modifier');edit.type='button';
  edit.setAttribute('aria-label','Modifier : '+task.title);
  edit.onclick=()=>{const offer=state.d?.offres.find(o=>o.id===task.offre_id);if(offer)editOfferTask(offer,task)};
  actions.append(edit);
 }
 item.append(copy,actions);return item;
}
async function refreshDot(){
 if(feedBusy||document.hidden)return;feedBusy=true;const observedVersion=taskVersion;
 try{
  const [s,t]=await Promise.allSettled([dotFeed('dot-status'),dotFeed('dot-tasks')]);
  if(s.status==='fulfilled'){lastDot=s.value;}showDot();
  if(t.status==='fulfilled'&&!taskBusy&&taskVersion===observedVersion){
   taskRows=arr(t.value);renderDotTasks();
  }
 }finally{feedBusy=false}
}
const ai={etag:null,dirty:false,busy:false};
const aiKeys=['profil','style','retours'];
const aiValues=()=>Object.fromEntries(aiKeys.map(k=>[k,q('#ai-'+k).value]));
const aiStatus=(text)=>{q('#ai-status').textContent=text};
function aiReady(ready){q('#ai-fields').disabled=!ready}
function showAi(data,etag){
 for(const k of aiKeys)q('#ai-'+k).value=data[k];
 ai.etag=etag;ai.dirty=false;
 q('#ai-meta').textContent=data.updated_at?'Enregistré le '+fmt(data.updated_at)+' · '+(data.updated_by==='dot'?'Dot':'toi'):'Pas encore enregistré';
 q('#ai-reload').hidden=true;
}
async function loadAi(){
 if(ai.busy)return;ai.busy=true;aiReady(false);aiStatus('Chargement…');
 try{
  const r=await fetch('/ui/ai-profile',{cache:'no-store'});
  if(!r.ok)throw Error('Profil indisponible.');
  showAi(await r.json(),r.headers.get('etag'));aiStatus('');
 }catch(e){aiStatus(e.message);q('#ai-reload').hidden=false}
 finally{ai.busy=false;aiReady(!!ai.etag)}
}
q('#ai-tab').onclick=()=>tab('ai');
q('#ai-form').oninput=()=>{ai.dirty=true;aiStatus('Modifications non enregistrées.')};
q('#ai-reload').onclick=()=>{if(!ai.dirty||confirm('Recharger et abandonner les modifications non enregistrées ?'))loadAi()};
q('#ai-form').onsubmit=async e=>{
 e.preventDefault();if(!ai.etag||ai.busy)return;
 const draft=aiValues();ai.busy=true;aiReady(false);aiStatus('Enregistrement…');
 try{
  const r=await fetch('/ui/ai-profile',{method:'PUT',cache:'no-store',
   headers:{'Content-Type':'application/json','If-Match':ai.etag},body:JSON.stringify(draft)});
  const data=await r.json();if(!r.ok){if(r.status===409)q('#ai-reload').hidden=false;throw Error(data.error||'Enregistrement impossible.')}
  showAi(data,r.headers.get('etag'));aiStatus('Profil enregistré.');
 }catch(e){aiStatus(e.message)}finally{ai.busy=false;aiReady(true)}
};
q('#ai-copy').onclick=async()=>{
 const {profil,style}=aiValues();
 const copy=['Contexte pour aider à préparer mes candidatures. Adapte le texte à l’offre et au canal, sans plan de lettre imposé.',
  'Mon profil\n'+profil.trim(),'Ma façon d’écrire\n'+style.trim()].join('\n\n');
 try{await navigator.clipboard.writeText(copy);aiStatus(ai.dirty?'Contexte copié avec tes modifications non enregistrées.':'Contexte copié.')}
 catch{aiStatus('La copie automatique est indisponible. Tu peux sélectionner le profil et le style manuellement.')}
};
q('#reload').addEventListener('click',refreshDot);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshDot()});
load().then(refreshDot);
setInterval(refreshDot,10000);
setInterval(()=>{if(!document.hidden&&!q('#modal').open)load(true)},20000);
