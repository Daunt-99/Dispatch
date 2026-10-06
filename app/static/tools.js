/* Rarely used UI is loaded only when requested; exports are generated on demand. */
let loaded;
export async function open(kind,ctx){
 if(!loaded)loaded=fetch('/static/tools.html').then(r=>{if(!r.ok)throw Error('Export UI could not load. Try again.');return r.text();}).then(html=>{document.body.insertAdjacentHTML('beforeend',html);for(const name of ['export','print'])document.getElementById(`close-${name}`).onclick=()=>document.getElementById(`${name}-dialog`).close();document.getElementById('print-now').onclick=()=>{const win=document.getElementById('print-frame').contentWindow;win.focus();win.print();};}).catch(error=>{loaded=null;throw error;});
 await loaded;
 const {$,node,result,apiFetch,current,toast}=ctx;
 const valid=()=>current()===result;
 const routeURL=suffix=>result.cached_sample?`/api/demo/${suffix}`:`/api/results/${result.artifact_id}/${suffix}`;
 async function request(suffix){const response=await apiFetch(routeURL(suffix));const data=await response.json();if(!response.ok)throw Error(globalThis.DispatchPlans.errorMessage(data));return data;}
 if(kind==='print'){
  const html=result.driver_sheet_html||(await request('driver-sheet')).driver_sheet_html;
  if(!valid())return;$('print-frame').srcdoc=html;$('print-dialog').showModal();return;
 }
 const exports=result.vehicle_routes.every(r=>r.exports)?{vehicles:result.vehicle_routes.map(r=>({exports:r.exports}))}:await request('exports');
 if(!valid())return;
 $('export-source').textContent=result.cached_sample?'Cached Chicago sample — previously optimized; not a live result.':'Exports from your last live optimization.';
 $('export-vehicle').replaceChildren(...result.vehicle_routes.map((r,i)=>{const option=node('option','',r.vehicle_name);option.value=String(i);return option;}));$('export-vehicle').value='0';
 function links(){const index=Number($('export-vehicle').value),route=result.vehicle_routes[index],data=exports.vehicles[index].exports;
  [['google-links','google_maps'],['google-leg-links','google_maps_legs'],['apple-links','apple_maps']].forEach(([id,key])=>{$(id).replaceChildren(...data[key].map(item=>{const link=node('a','',item.label+(item.cue?` · ${item.cue} ↗`:''));link.href=item.url;link.target='_blank';link.rel='noopener noreferrer';return link;}));});
  if(!route.legs.length)$('google-links').append(node('p','','No deliveries assigned to this vehicle.'));
 }
 function download(format){if(!valid())return;const index=Number($('export-vehicle').value),url=URL.createObjectURL(new Blob([exports.vehicles[index].exports[format]],{type:format==='csv'?'text/csv;charset=utf-8':'application/gpx+xml;charset=utf-8'})),link=node('a');link.href=url;link.download=`dispatch-${result.cached_sample?'cached-sample-':''}vehicle-${index+1}.${format}`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);toast(`${format.toUpperCase()} exported${result.cached_sample?' from the cached sample':''}.`);}
 $('export-vehicle').onchange=links;$('csv-btn').onclick=()=>download('csv');$('gpx-btn').onclick=()=>download('gpx');links();$('export-dialog').showModal();
}
