/* Browser-local plans/customers. No accounts, keys, solver snapshots or automatic uploads. */
(function(root){
'use strict';
const key='dispatch-library-v1',limits={plans:20,customers:100};
function read(storage){try{const data=JSON.parse(storage.getItem(key));return {plans:Array.isArray(data?.plans)?data.plans.slice(0,20):[],customers:Array.isArray(data?.customers)?data.customers.slice(0,100):[]};}catch{return {plans:[],customers:[]};}}
function write(storage,data){storage.setItem(key,JSON.stringify(data));}
function put(storage,kind,name,value){name=name.trim();if(!name||name.length>80)throw Error('Use a name of 1–80 characters.');if(!limits[kind])throw Error('Unknown library section.');const data=read(storage),items=data[kind],existing=items.find(p=>p.name===name);if(!existing&&items.length>=limits[kind])throw Error(`Library limit reached (${limits[kind]}). Remove an entry first.`);
 const item={name,value:structuredClone(value),savedAt:new Date().toISOString()};if(existing)items[items.indexOf(existing)]=item;else items.push(item);write(storage,data);return item;}
function remove(storage,kind,name){const data=read(storage);data[kind]=data[kind].filter(p=>p.name!==name);write(storage,data);}
function open(ctx){const {node,getState,loadPlan,addCustomer,toast}=ctx;let dialog=document.getElementById('library-dialog');if(dialog)dialog.remove();dialog=node('dialog');dialog.id='library-dialog';document.body.append(dialog);
 const heading=node('div','dialog-heading');heading.append(node('h2','','Plans & customers'));const close=node('button','icon-button','×');close.setAttribute('aria-label','Close library');close.onclick=()=>dialog.close();heading.append(close);dialog.append(heading,node('p','','Stored on this browser only. Use Save plan for a file backup. Saving an existing name replaces it.'));
 const status=node('p');status.setAttribute('role','status');const name=node('input');name.maxLength=80;name.placeholder='e.g. Monday deliveries';name.setAttribute('aria-label','Plan name');const save=node('button','button primary','Save named plan');const body=node('div');dialog.append(name,save,status,body);
 const action=(label,fn)=>{const b=node('button','button secondary',label);b.onclick=async()=>{try{await fn();}catch(e){status.textContent=e.message;}};return b;};
 const render=()=>{body.replaceChildren();const data=read(localStorage);body.append(node('h3','','Saved plans'));data.plans.forEach(p=>{const row=node('section','library-row');row.append(node('strong','',p.name),action('Load a copy',async()=>{await loadPlan(structuredClone(p.value));dialog.close();}),action('Remove',()=>{remove(localStorage,'plans',p.name);render();}));body.append(row);});if(!data.plans.length)body.append(node('p','','No named plans yet.'));
 body.append(node('h3','','Customer address book'));getState().stops.forEach(p=>body.append(action(`Save ${p.name} as customer`,()=>{const value={...p};delete value.id;put(localStorage,'customers',p.name,value);render();status.textContent='Customer saved.';})));
 data.customers.forEach(p=>{const row=node('section','library-row');row.append(node('strong','',p.name),action('Add to plan',()=>{addCustomer(structuredClone(p.value));dialog.close();}),action('Remove',()=>{remove(localStorage,'customers',p.name);render();}));body.append(row);});};
 save.onclick=()=>{try{put(localStorage,'plans',name.value,DispatchPlans.file(getState()));render();status.textContent='Named plan saved. Export a JSON backup before clearing browser data.';}catch(e){status.textContent=`Could not save: ${e.message}`;toast(status.textContent);}};render();dialog.showModal();}
const api={read,put,remove,open};if(typeof module==='object'&&module.exports)module.exports=api;else root.DispatchLibrary=api;
})(typeof globalThis==='object'?globalThis:this);
