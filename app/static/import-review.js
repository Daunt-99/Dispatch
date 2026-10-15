/* Address-only imports stay uncommitted until every location is explicitly chosen. */
window.DispatchImport={review(entries,{container,node,search,signal}){return new Promise((resolve,reject)=>{
  const rows=structuredClone(entries);const choices=new Map();
  const fail=()=>reject(new DOMException('Import closed','AbortError'));signal.addEventListener('abort',fail,{once:true});
  const finish=()=>{if(rows.every(r=>Number.isFinite(r.stop.lat)&&Number.isFinite(r.stop.lng))){signal.removeEventListener('abort',fail);resolve(rows.map(r=>r.stop));}};
  container.replaceChildren(node('p','','Confirm each address below. Search text is sent to Photon; nothing changes until Apply.'));
  rows.forEach(r=>{const card=node('section','address-review');card.append(node('strong','',`Row ${r.row} · ${r.stop.name}`));container.append(card);
    if(Number.isFinite(r.stop.lat)&&Number.isFinite(r.stop.lng)){card.append(node('p','',r.stop.address||`${r.stop.lat}, ${r.stop.lng}`));return;}
    const input=node('input');input.value=r.stop.address;input.maxLength=200;input.setAttribute('aria-label',`Search address for row ${r.row}`);
    const button=node('button','button secondary','Find matching locations');button.type='button';const status=node('p');status.setAttribute('role','status');const list=node('div');card.append(input,button,status,list);
    button.onclick=async()=>{button.disabled=true;list.replaceChildren();delete r.stop.lat;delete r.stop.lng;const query=input.value.trim();
      try{if(query.length<3)throw Error('Enter at least three characters.');const data=await search(query,signal);if(signal.aborted)return;status.textContent=data.places.length?'Choose the correct location; matches are not automatically verified.':'No matches. Add a street, city or postcode and try again.';
        data.places.forEach(p=>{const choice=node('button','place-choice',`${p.name} · ${p.address} (${p.lat.toFixed(5)}, ${p.lng.toFixed(5)})`);choice.type='button';choice.onclick=()=>{if(signal.aborted)return;Object.assign(r.stop,{lat:p.lat,lng:p.lng,address:p.address||input.value});list.replaceChildren(node('p','',`Selected: ${p.name} · ${p.address}`));const link=node('a','','Review this pin on OpenStreetMap ↗');link.href=`https://www.openstreetmap.org/?mlat=${p.lat}&mlon=${p.lng}#map=16/${p.lat}/${p.lng}`;link.target='_blank';link.rel='noopener';list.append(link);input.disabled=true;button.hidden=true;status.textContent='Location confirmed.';choices.set(r.row,true);finish();};list.append(choice);});
      }catch(e){if(!signal.aborted)status.textContent=e.message;}finally{button.disabled=false;}
    };
  });finish();
});}};
