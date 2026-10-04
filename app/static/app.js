'use strict';
const $ = id => document.getElementById(id);
const sample = {
  depot: {id:'depot',name:'West Loop depot',lat:41.8825,lng:-87.6521},
  stops: [
    {id:'s1',name:'Lincoln Park',lat:41.9211,lng:-87.6513},
    {id:'s2',name:'South Loop',lat:41.8566,lng:-87.6272},
    {id:'s3',name:'Wicker Park',lat:41.9088,lng:-87.6778},
    {id:'s4',name:'Streeterville',lat:41.8931,lng:-87.6212},
    {id:'s5',name:'Logan Square',lat:41.9287,lng:-87.7065},
    {id:'s6',name:'River North',lat:41.8924,lng:-87.6347},
    {id:'s7',name:'Ukrainian Village',lat:41.8991,lng:-87.6842},
    {id:'s8',name:'Lakeview',lat:41.9401,lng:-87.6534},
    {id:'s9',name:'Fulton Market',lat:41.8865,lng:-87.6489},
    {id:'s10',name:'Old Town',lat:41.9104,lng:-87.6376}
  ],returnToDepot:true,serviceMinutes:3,startTime:'09:00'
};
let state = structuredClone(sample), result = null, editingId = null, adding = false, busy = false, placement = false, toastTimer;
let searchTimer, searchController, searchVersion=0, suggestions=[], activeSuggestion=-1, searchNeedsSelection=false, selectedAddress='', locationReady=true;
try {
  const saved = JSON.parse(localStorage.getItem('dispatch-route-v1'));
  const valid = p => p && typeof p.id === 'string' && p.id.length <= 80 && typeof p.name === 'string' && p.name.trim().length > 0 && p.name.length <= 120 && Number.isFinite(p.lat) && Math.abs(p.lat) <= 90 && Number.isFinite(p.lng) && Math.abs(p.lng) <= 180;
  if (saved && valid(saved.depot) && Array.isArray(saved.stops) && saved.stops.length >= 2 && saved.stops.length <= 10 && saved.stops.every(valid) && new Set([saved.depot.id,...saved.stops.map(p=>p.id)]).size === saved.stops.length+1 && typeof saved.returnToDepot === 'boolean' && [0,1,3,5,10,15].includes(saved.serviceMinutes) && /^([01]\d|2[0-3]):[0-5]\d$/.test(saved.startTime)) state=saved;
} catch {}
const animateMap = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const map = L.map('map',{
  zoomControl:false,
  zoomAnimation:animateMap,
  fadeAnimation:animateMap,
  markerZoomAnimation:animateMap,
  wheelPxPerZoomLevel:180,
  wheelDebounceTime:80,
  zoomSnap:0.5,
  zoomDelta:0.5
}).setView([41.900,-87.661],12);
// CSS layout changes can resize the map without a window resize event.
let mapWidth=$('map').clientWidth, mapHeight=$('map').clientHeight, resizeFrame;
new ResizeObserver(()=>{
  const width=$('map').clientWidth, height=$('map').clientHeight;
  if(width===mapWidth&&height===mapHeight)return;
  mapWidth=width;mapHeight=height;
  cancelAnimationFrame(resizeFrame);
  resizeFrame=requestAnimationFrame(()=>map.invalidateSize({pan:false,animate:false,debounceMoveend:true}));
}).observe($('map'));
L.control.zoom({position:'topright'}).addTo(map);
const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{
  maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
}).addTo(map);
let tileWarning = false;
tiles.on('tileerror',()=>{if(!tileWarning){tileWarning=true;toast('Some map tiles could not load. Check your internet connection.');}});
let markers = new Map(), routeLayer = null;
const pointById = id => [state.depot,...state.stops].find(p=>p.id===id);
const node = (tag, cls, text) => {const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
const mins = seconds => Math.round(seconds/60);
function duration(seconds){const m=mins(seconds);return m>=60?`${Math.floor(m/60)}h ${m%60}m`:`${m} min`;}
function arrival(seconds){const [h,m]=state.startTime.split(':').map(Number);const total=h*60+m+Math.round(seconds/60);const day=Math.floor(total/1440);return `${String(Math.floor(total/60)%24).padStart(2,'0')}:${String(total%60).padStart(2,'0')}${day?` (+${day}d)`:''}`;}
function toast(text){clearTimeout(toastTimer);$('toast').textContent=text;$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,4500);}
function save(){try{localStorage.setItem('dispatch-route-v1',JSON.stringify(state));}catch{}}
function dirty(message='Stops updated. Optimize again to refresh the route.'){
  result=null;if(routeLayer){map.removeLayer(routeLayer);routeLayer=null;}
  $('total-time').innerHTML='—<small>min</small>';$('distance').innerHTML='—<small>km</small>';$('saved-time').innerHTML='—<small>min</small>';
  $('result-title').textContent='Ready when you are';$('result-badge').className='result-badge';$('result-badge').textContent=`${state.stops.length} delivery stops`;
  $('drive-detail').textContent='Including time at stops';$('saved-detail').textContent='Compared with entered order';$('result-note').textContent=message;
  $('itinerary').hidden=true;$('export-btn').disabled=true;$('planner-status').className='';$('planner-status').textContent=message;save();render();
}
function icon(number,depot){return L.divIcon({className:'delivery-marker',html:`<div class="pin ${depot?'depot-pin':''}">${depot?'⌂':number}</div>`,iconSize:[35,35],iconAnchor:[17,17]});}
function render(){
  document.querySelector('.map-header > span').textContent=result?'Pins show visit order · Drag to move':'Drag pins to move stops';
  $('stop-count').textContent=`${state.stops.length} stops`;$('depot-btn').textContent=state.depot.name;$('depot-coords').textContent=`${state.depot.lat.toFixed(4)}, ${state.depot.lng.toFixed(4)}`;
  $('return-toggle').checked=state.returnToDepot;$('service-time').value=String(state.serviceMinutes);$('start-time').value=state.startTime;
  $('add-btn').disabled=busy||state.stops.length>=10;$('map-add-btn').disabled=busy||state.stops.length>=10;
  $('add-btn').lastChild.textContent=state.stops.length>=10?' 10-stop limit reached':' Add delivery stop';
  $('stop-list').replaceChildren();
  state.stops.forEach((p,i)=>{
    const li=node('li','stop-row');li.append(node('span','stop-number',i+1));
    const edit=node('button','stop-edit');edit.type='button';edit.disabled=busy;edit.setAttribute('aria-label',`Edit ${p.name}`);
    edit.append(node('strong','',p.name),node('span','',p.address||`${p.lat.toFixed(4)}, ${p.lng.toFixed(4)}`));edit.onclick=()=>openEditor(p.id);li.append(edit);
    const move=node('div','move-buttons');
    [-1,1].forEach(d=>{const b=node('button','',d===-1?'⌃':'⌄');b.disabled=busy||(d===-1?i===0:i===state.stops.length-1);b.setAttribute('aria-label',`Move ${p.name} ${d===-1?'up':'down'}`);b.onclick=()=>{[state.stops[i],state.stops[i+d]]=[state.stops[i+d],state.stops[i]];dirty('Entered order changed. Optimize to compare.');};move.append(b);});li.append(move);$('stop-list').append(li);
  });
  markers.forEach(m=>map.removeLayer(m));markers.clear();
  [state.depot,...state.stops].forEach((p,i)=>{
    const seq=result?result.order.indexOf(p.id):i;
    const marker=L.marker([p.lat,p.lng],{icon:icon(seq,i===0),draggable:!busy,keyboard:true,title:`${p.name} — drag to move or press Enter to edit`,alt:p.name}).addTo(map);
    const label=node('span','',p.name);marker.bindTooltip(label,{direction:'top',offset:[0,-12]});
    marker.on('click',()=>{if(!busy)openEditor(p.id);});
    marker.on('dragend',()=>{const pos=marker.getLatLng();p.lat=Number(pos.lat.toFixed(6));p.lng=Number(pos.lng.toFixed(6));p.address='';dirty(`${p.name} moved. Optimize to refresh.`);});
    markers.set(p.id,marker);
  });
}
function fit(){map.invalidateSize({pan:false,animate:false});map.fitBounds(L.latLngBounds([state.depot,...state.stops].map(p=>[p.lat,p.lng])),{padding:[55,60],maxZoom:14,animate:false});}
function openEditor(id=null,latlng=null){
  if(busy)return;adding=id===null;editingId=id;
  if(adding&&state.stops.length>=10){toast('A route supports up to 10 delivery stops. Remove a stop first.');return;}
  const p=id?pointById(id):{name:`Delivery ${state.stops.length+1}`,lat:latlng?.lat??map.getCenter().lat,lng:latlng?.lng??map.getCenter().lng};
  $('dialog-title').textContent=adding?'Add delivery stop':id===state.depot.id?'Edit starting point':'Edit delivery stop';
  $('location-name').value=p.name;$('location-lat').value=p.lat.toFixed(6);$('location-lng').value=p.lng.toFixed(6);
  resetSearch();selectedAddress=p.address||'';locationReady=!adding||latlng!==null;
  $('location-search').value=p.address||'';$('manual-location').open=false;
  showSelected(selectedAddress||(!adding?'Current map pin. Search above to choose a new location.':latlng?'Using the pin you placed on the map.':''));
  $('delete-stop').hidden=adding||id===state.depot.id;$('delete-stop').disabled=state.stops.length<=2;
  $('delete-stop').title=state.stops.length<=2?'Keep at least two stops':'';$('location-dialog').showModal();$('location-search').focus();
}
$('location-form').onsubmit=e=>{e.preventDefault();if(searchNeedsSelection||!locationReady){$('location-search').setCustomValidity('Choose a matching location, or enter coordinates below.');$('location-search').reportValidity();return;}const name=$('location-name').value.trim();if(!name){$('location-name').setCustomValidity('Enter a location name.');$('location-name').reportValidity();return;}
  const p={name,lat:Number($('location-lat').value),lng:Number($('location-lng').value),address:selectedAddress};
  if(adding){state.stops.push({id:crypto.randomUUID(),...p});}else{Object.assign(pointById(editingId),p);}
  $('location-dialog').close();dirty();fit();};
$('location-name').oninput=()=>$('location-name').setCustomValidity('');
$('close-dialog').onclick=()=>$('location-dialog').close();$('location-dialog').addEventListener('close',()=>{$('location-name').setCustomValidity('');resetSearch();});
function resetSearch(){clearTimeout(searchTimer);searchController?.abort();searchVersion++;suggestions=[];activeSuggestion=-1;searchNeedsSelection=false;$('location-search').setCustomValidity('');closeSuggestions();$('search-status').textContent='Type at least 3 characters to find a location.';}
function closeSuggestions(){$('place-results').hidden=true;$('location-search').setAttribute('aria-expanded','false');$('location-search').removeAttribute('aria-activedescendant');}
function showSelected(text){$('selected-place').textContent=text;$('selected-place').hidden=!text;}
function selectPlace(index){const p=suggestions[index];if(!p)return;clearTimeout(searchTimer);searchController?.abort();searchVersion++;$('location-search').value=`${p.name}, ${p.address}`.slice(0,200);$('location-search').setCustomValidity('');$('location-name').value=p.name;$('location-lat').value=p.lat;$('location-lng').value=p.lng;selectedAddress=p.address;searchNeedsSelection=false;locationReady=true;showSelected(p.address||p.name);closeSuggestions();$('search-status').textContent='Location selected. Its map pin will move when you save.';}
function highlightSuggestion(index){activeSuggestion=index;[...$('place-results').children].forEach((e,i)=>{e.setAttribute('aria-selected',String(i===index));e.classList.toggle('active',i===index);});if(index>=0){$('location-search').setAttribute('aria-activedescendant',`place-option-${index}`);$('place-results').children[index]?.scrollIntoView({block:'nearest'});}else{$('location-search').removeAttribute('aria-activedescendant');}}
async function searchPlaces(query,version){
  searchController=new AbortController();const controller=searchController;
  $('search-status').textContent='Searching for matching locations…';
  try{const response=await fetch(`/api/places?${new URLSearchParams({q:query})}`,{signal:controller.signal});const data=await response.json();if(version!==searchVersion||!$('location-dialog').open)return;if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Place search failed. Please try again.');
    suggestions=data.places;activeSuggestion=-1;$('place-results').replaceChildren();
    suggestions.forEach((p,i)=>{const option=node('div','place-option');option.id=`place-option-${i}`;option.setAttribute('role','option');option.setAttribute('aria-selected','false');option.append(node('strong','',p.name),node('span','',p.address));option.onpointerdown=e=>e.preventDefault();option.onclick=()=>selectPlace(i);$('place-results').append(option);});
    $('place-results').hidden=suggestions.length===0;$('location-search').setAttribute('aria-expanded',String(suggestions.length>0));$('search-status').textContent=suggestions.length?'Choose the correct address. Photon · © OpenStreetMap contributors':'No matches. Try adding a city or street address, or enter coordinates below.';
  }catch(error){if(error.name!=='AbortError'&&version===searchVersion){closeSuggestions();$('search-status').textContent=error.message;}}
}
$('location-search').oninput=()=>{clearTimeout(searchTimer);searchController?.abort();const version=++searchVersion;$('location-search').setCustomValidity('');closeSuggestions();suggestions=[];activeSuggestion=-1;const query=$('location-search').value.trim();searchNeedsSelection=!!query;showSelected('');$('search-status').textContent=query.length>=3?'Searching shortly…':'Type at least 3 characters to find a location.';if(query.length>=3)searchTimer=setTimeout(()=>searchPlaces(query,version),600);};
$('location-search').onkeydown=e=>{if(e.key==='ArrowDown'||e.key==='ArrowUp'){if(!suggestions.length||$('place-results').hidden)return;e.preventDefault();highlightSuggestion(e.key==='ArrowDown'?(activeSuggestion+1)%suggestions.length:(activeSuggestion<=0?suggestions.length-1:activeSuggestion-1));}else if(e.key==='Enter'){e.preventDefault();if(activeSuggestion>=0&&!$('place-results').hidden)selectPlace(activeSuggestion);else if($('location-search').value.trim().length>=3){clearTimeout(searchTimer);searchController?.abort();searchPlaces($('location-search').value.trim(),++searchVersion);}}else if(e.key==='Escape'&&!$('place-results').hidden){e.preventDefault();e.stopPropagation();closeSuggestions();}};
$('location-search').onblur=()=>closeSuggestions();
$('location-search').onfocus=()=>{if(suggestions.length&&searchNeedsSelection){$('place-results').hidden=false;$('location-search').setAttribute('aria-expanded','true');}};
['location-lat','location-lng'].forEach(id=>$(id).addEventListener('input',()=>{resetSearch();searchNeedsSelection=false;locationReady=true;selectedAddress='';$('location-search').value='';showSelected('Using your entered coordinates.');}));
$('delete-stop').onclick=()=>{state.stops=state.stops.filter(p=>p.id!==editingId);$('location-dialog').close();dirty();};
$('depot-btn').onclick=$('edit-depot').onclick=()=>openEditor(state.depot.id);$('add-btn').onclick=()=>openEditor();$('fit-btn').onclick=fit;
function setPlacement(value){placement=value;$('map-add-btn').classList.toggle('active',value);$('map-add-btn').textContent=value?'Cancel placing':'+ Place a stop';$('map').style.cursor=value?'crosshair':'';}
$('map-add-btn').onclick=()=>{setPlacement(!placement);if(placement)toast('Click the map to place a new delivery stop.');};
map.on('click',e=>{if(placement&&!busy){setPlacement(false);openEditor(null,e.latlng);}});
$('return-toggle').onchange=e=>{state.returnToDepot=e.target.checked;dirty('Trip type changed. Optimize to refresh.');};
$('service-time').onchange=e=>{state.serviceMinutes=Number(e.target.value);dirty('Stop time changed. Optimize to refresh.');};
$('start-time').onchange=e=>{if(!e.target.value){e.target.value=state.startTime;return;}state.startTime=e.target.value;save();if(result)renderItinerary();};
$('reset-btn').onclick=()=>{state=structuredClone(sample);setPlacement(false);dirty('Sample route loaded. Ready to optimize.');fit();optimize();};
function setBusy(value){
  busy=value;document.body.classList.toggle('busy',value);
  ['optimize-btn','reset-btn','depot-btn','edit-depot','return-toggle','service-time','start-time'].forEach(id=>$(id).disabled=value);
  $('optimize-btn').querySelector('span').textContent=value?'Finding the fastest route…':'Optimize route';render();
}
function metric(id,value,unit){$(id).replaceChildren(document.createTextNode(value),node('small','',unit));}
function renderResult(){
  $('result-title').textContent='Your route is ready';$('result-badge').textContent=result.optimal?'Fastest order verified':'Best order found';$('result-badge').className='result-badge success';
  if(result.total_seconds>=3600){metric('total-time',`${Math.floor(mins(result.total_seconds)/60)}h ${mins(result.total_seconds)%60}`,'min');}else{metric('total-time',mins(result.total_seconds),'min');}
  metric('distance',(result.distance_meters/1000).toFixed(1),'km');metric('saved-time',mins(result.saved_seconds),'min');
  $('drive-detail').textContent=`${duration(result.drive_seconds)} drive + ${state.stops.length*state.serviceMinutes} min at stops`;
  $('saved-detail').textContent=`${result.saved_percent}% less driving time`;
  $('result-note').textContent=`Entered order: ${duration(result.baseline_seconds)} driving · Optimized: ${duration(result.drive_seconds)}`;
  $('planner-status').className='';$('planner-status').textContent=result.optimal?'Fastest order verified for these road estimates.':'Search limit reached. This order may improve further.';
  $('export-btn').disabled=false;renderItinerary();
}
function renderItinerary(){
  $('itinerary').hidden=false;$('finish-time').textContent=`Finish at ${arrival(result.total_seconds)}`;$('itinerary-list').replaceChildren();
  const rows=[{id:state.depot.id,seq:0,time:0,description:'Depart from depot'},...result.legs.map((leg,i)=>({id:leg.to_id,seq:leg.is_return?'⌂':i+1,time:leg.arrival_seconds,description:`${duration(leg.duration_seconds)} drive · ${(leg.distance_meters/1000).toFixed(1)} km${leg.is_return?' · Return to depot':` · ${state.serviceMinutes} min delivery`}`}))];
  rows.forEach(r=>{const row=node('div','itinerary-row');row.append(node('span','stop-number',r.seq||'⌂'));const details=node('div');details.append(node('strong','',pointById(r.id).name),node('p','',r.description));row.append(details,node('span','itinerary-time',arrival(r.time)));$('itinerary-list').append(row);});
}
async function optimize(){
  if(busy)return;setPlacement(false);setBusy(true);$('planner-status').className='';$('planner-status').textContent='Fetching road times and solving the delivery order…';
  const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),90000);
  try{
    const response=await fetch('/api/optimize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({depot:state.depot,stops:state.stops,return_to_depot:state.returnToDepot,service_minutes:state.serviceMinutes}),signal:controller.signal});
    const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Check your stop coordinates and try again.');
    result=data;if(routeLayer)map.removeLayer(routeLayer);routeLayer=L.geoJSON(result.geometry,{style:{color:'#f36340',weight:5,opacity:.9,lineCap:'round',lineJoin:'round'}}).addTo(map);
    routeLayer.bringToBack();map.invalidateSize({pan:false,animate:false});map.fitBounds(routeLayer.getBounds().extend(L.latLngBounds([state.depot,...state.stops].map(p=>[p.lat,p.lng]))),{padding:[55,60],animate:false});renderResult();
    const moved=result.snapped_locations.filter(p=>p.distance_meters>200);if(moved.length)toast(`${moved.length} pin${moved.length===1?' was':'s were'} snapped over 200 m to a drivable road.`);
  }catch(error){$('planner-status').className='error';$('planner-status').textContent=error.name==='AbortError'?'The request timed out. Try optimizing again.':error.message;toast($('planner-status').textContent);}
  finally{clearTimeout(timeout);setBusy(false);}
}
$('optimize-btn').onclick=optimize;
$('export-btn').onclick=()=>{
  if(!result)return;
  const csvCell=value=>'"'+String(value).replaceAll('"','""')+'"';
  const safeName=value=>/^[=+\-@\t\r]/.test(value)?"'"+value:value;
  const rows=[['Sequence','Location','Latitude','Longitude','Arrival','Drive minutes','Distance km','Service minutes'],[0,safeName(state.depot.name),state.depot.lat,state.depot.lng,arrival(0),0,0,0],...result.legs.map((leg,i)=>{const p=pointById(leg.to_id);return [i+1,safeName(p.name),p.lat,p.lng,arrival(leg.arrival_seconds),(leg.duration_seconds/60).toFixed(2),(leg.distance_meters/1000).toFixed(2),leg.is_return?0:state.serviceMinutes];})];
  const url=URL.createObjectURL(new Blob(['\uFEFF'+rows.map(row=>row.map(csvCell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));const link=node('a');link.href=url;link.download='dispatch-itinerary.csv';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('Itinerary exported.');
};
render();fit();optimize();
