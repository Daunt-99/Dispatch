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
  ],returnToDepot:true,serviceMinutes:3,startTime:'09:00',currentMode:false,currentPosition:null,completedStopIds:[],vehicles:[{id:'v1',name:'Vehicle 1',capacity:null}]
};
let state = structuredClone(sample), result = null, editingId = null, adding = false, busy = false, placement = false, toastTimer;
let searchTimer, searchController, searchVersion=0, suggestions=[], activeSuggestion=-1, searchNeedsSelection=false, selectedAddress='', locationReady=true;
try {
  const saved = JSON.parse(localStorage.getItem('dispatch-route-v1'));
  const validWindow = w => !w || (typeof w.opens==='string'&&typeof w.closes==='string'&&/^([01]\d|2[0-3]):[0-5]\d$/.test(w.opens)&&/^([01]\d|2[0-3]):[0-5]\d$/.test(w.closes)&&w.opens<=w.closes);
  const valid = p => p && typeof p.id === 'string' && p.id.length <= 80 && typeof p.name === 'string' && p.name.trim().length > 0 && p.name.length <= 120 && validWindow(p.time_window) && Number.isFinite(p.lat) && Math.abs(p.lat) <= 90 && Number.isFinite(p.lng) && Math.abs(p.lng) <= 180;
  if (saved && valid(saved.depot) && Array.isArray(saved.stops) && saved.stops.length >= 2 && saved.stops.length <= 10 && saved.stops.every(valid) && new Set([saved.depot.id,...saved.stops.map(p=>p.id)]).size === saved.stops.length+1 && typeof saved.returnToDepot === 'boolean' && (Number.isInteger(saved.serviceMinutes)&&saved.serviceMinutes>=0&&saved.serviceMinutes<=60) && /^([01]\d|2[0-3]):[0-5]\d$/.test(saved.startTime)) {state={...sample,...saved};state.currentPosition=valid(saved.currentPosition)&&![saved.depot,...saved.stops].some(p=>p.id===saved.currentPosition.id)?saved.currentPosition:null;state.vehicles=Array.isArray(saved.vehicles)&&saved.vehicles.length>=1&&saved.vehicles.length<=4&&new Set(saved.vehicles.map(v=>v.id)).size===saved.vehicles.length&&saved.vehicles.every(v=>typeof v.id==='string'&&v.id.length>0&&typeof v.name==='string'&&v.name.trim()&&v.name.length<=80&&(v.capacity===null||Number.isInteger(v.capacity)&&v.capacity>=0&&v.capacity<=1000000))?saved.vehicles:structuredClone(sample.vehicles);state.currentMode=!!saved.currentMode;state.completedStopIds=Array.isArray(saved.completedStopIds)?[...new Set(saved.completedStopIds)].filter(id=>saved.stops.some(p=>p.id===id)):[];}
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
const pointById = id => [state.depot,...state.stops,state.currentPosition].filter(Boolean).find(p=>p.id===id);
const node = (tag, cls, text) => {const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
const mins = seconds => Math.round(seconds/60);
function duration(seconds){const m=mins(seconds);return m>=60?`${Math.floor(m/60)}h ${m%60}m`:`${m} min`;}
function arrival(seconds){const [h,m]=state.startTime.split(':').map(Number);const total=h*60+m+Math.round(seconds/60);const day=Math.floor(total/1440);return `${String(Math.floor(total/60)%24).padStart(2,'0')}:${String(total%60).padStart(2,'0')}${day?` (+${day}d)`:''}`;}
function toast(text){clearTimeout(toastTimer);$('toast').textContent=text;$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,4500);}
function save(){try{localStorage.setItem('dispatch-route-v1',JSON.stringify(state));}catch{}}
function dirty(message='Stops updated. Optimize again to refresh the route.'){
  result=null;renderVehicleLegend();if(routeLayer){map.removeLayer(routeLayer);routeLayer=null;}
  $('total-time').innerHTML='—<small>min</small>';$('distance').innerHTML='—<small>km</small>';$('saved-time').innerHTML='—<small>min</small>';
  $('result-title').textContent='Ready when you are';$('result-badge').className='result-badge';$('result-badge').textContent=`${state.stops.length} delivery stops`;
  $('drive-detail').textContent='Including time at stops';$('saved-detail').textContent='Compared with entered order';$('result-note').textContent=message;
  $('print-btn').disabled=true;$('print-dialog').close();$('itinerary').hidden=true;$('export-dialog').close();$('export-btn').disabled=true;$('planner-status').className='';$('planner-status').textContent=message;save();render();
}
function reorderStops(fromId,toId){
  state.stops=DispatchRoutes.reorder(state.stops,fromId,toId);save();
  if(result){renderResult();render();$('planner-status').textContent='Entered order changed. Comparison updated from the same road matrix.';}else dirty('Entered order changed. Optimize to compare road costs.');
}
function icon(number,depot,color='#f36340'){return L.divIcon({className:'delivery-marker',html:`<div class="pin ${depot?'depot-pin':''}" style="${depot?'':`background:${color}`}">${depot?'⌂':number}</div>`,iconSize:[35,35],iconAnchor:[17,17]});}
function render(){
  document.querySelector('.map-header > span').textContent=result?'Pins show visit order · Drag to move':'Drag pins to move stops';
  $('vehicle-count').textContent=String(state.vehicles?.length||1);$('vehicle-count-label').textContent=`${state.vehicles?.length||1} ${(state.vehicles?.length||1)===1?'vehicle':'vehicles'}`;
  $('stop-count').textContent=`${state.stops.length} stops`;$('depot-btn').textContent=state.depot.name;$('depot-coords').textContent=`${state.depot.lat.toFixed(4)}, ${state.depot.lng.toFixed(4)}`;
  renderVehicleSettings();
  $('return-toggle').checked=state.returnToDepot;if(!$('service-time').querySelector(`option[value="${state.serviceMinutes}"]`)){const option=node('option','',`${state.serviceMinutes} minutes`);option.value=String(state.serviceMinutes);$('service-time').append(option);}$('service-time').value=String(state.serviceMinutes);$('start-time').value=state.startTime;
  $('current-toggle').checked=!!state.currentMode;
  $('current-label').textContent=state.currentPosition?`Current position: ${state.currentPosition.lat.toFixed(4)}, ${state.currentPosition.lng.toFixed(4)}${state.currentMode?' · Check delivered stops in the list.':''}`:'No current position set. Use your location or set it on the map.';
  $('add-btn').disabled=busy||state.stops.length>=10;$('map-add-btn').disabled=busy||state.stops.length>=10;
  $('add-btn').lastChild.textContent=state.stops.length>=10?' 10-stop limit reached':' Add delivery stop';
  $('stop-list').replaceChildren();
  state.stops.forEach((p,i)=>{
    const li=node('li','stop-row');
    const handle=node('button','drag-handle','⠿');handle.type='button';handle.draggable=false;handle.disabled=busy;handle.setAttribute('aria-label',`Drag ${p.name} to reorder`);
    li.dataset.stopId=p.id;
    const clearDrag=()=>document.querySelectorAll('.drop-target,.dragging').forEach(el=>el.classList.remove('drop-target','dragging'));
    handle.onpointerdown=e=>{if(busy||e.button!==0)return;e.preventDefault();handle.setPointerCapture(e.pointerId);li.classList.add('dragging');};
    handle.onpointermove=e=>{if(!handle.hasPointerCapture(e.pointerId))return;document.querySelectorAll('.drop-target').forEach(el=>el.classList.remove('drop-target'));document.elementFromPoint(e.clientX,e.clientY)?.closest('.stop-row')?.classList.add('drop-target');};
    handle.onpointerup=e=>{if(!handle.hasPointerCapture(e.pointerId))return;const target=document.elementFromPoint(e.clientX,e.clientY)?.closest('.stop-row');handle.releasePointerCapture(e.pointerId);clearDrag();if(target&&!busy)reorderStops(p.id,target.dataset.stopId);};
    handle.onpointercancel=clearDrag;
    handle.onkeydown=e=>{const d=e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0;if(d&&state.stops[i+d]&&!busy){e.preventDefault();reorderStops(p.id,state.stops[i+d].id);document.querySelectorAll('.drag-handle')[i+d]?.focus();}};
    li.append(handle,node('span','stop-number',i+1));
    if(state.currentMode){const delivered=node('input');delivered.type='checkbox';delivered.checked=state.completedStopIds.includes(p.id);delivered.disabled=busy;delivered.setAttribute('aria-label',`Delivered ${p.name}`);delivered.onchange=()=>{state.completedStopIds=delivered.checked?[...state.completedStopIds,p.id]:state.completedStopIds.filter(id=>id!==p.id);dirty('Remaining deliveries changed. Reoptimize from current position.');};li.append(delivered);li.classList.toggle('completed',delivered.checked);}
    const edit=node('button','stop-edit');edit.type='button';edit.disabled=busy;edit.setAttribute('aria-label',`Edit ${p.name}`);
    edit.append(node('strong','',p.name),node('span','',(p.address||`${p.lat.toFixed(4)}, ${p.lng.toFixed(4)}`)+(p.time_window?` · ${p.time_window.opens}–${p.time_window.closes}`:'')));edit.onclick=()=>openEditor(p.id);li.append(edit);
    const move=node('div','move-buttons');
    [-1,1].forEach(d=>{const b=node('button','',d===-1?'⌃':'⌄');b.disabled=busy||(d===-1?i===0:i===state.stops.length-1);b.setAttribute('aria-label',`Move ${p.name} ${d===-1?'up':'down'}`);b.onclick=()=>{reorderStops(p.id,state.stops[i+d].id);};move.append(b);});li.append(move);$('stop-list').append(li);
  });
  markers.forEach(m=>map.removeLayer(m));markers.clear();
  [state.depot,...state.stops,...(state.currentMode&&state.currentPosition?[state.currentPosition]:[])].forEach((p,i)=>{
    const assigned=result?.vehicle_routes?.find(r=>r.remaining_stop_ids.includes(p.id));
    const seq=state.currentMode&&state.completedStopIds.includes(p.id)?'✓':assigned?(result.vehicle_count>1?`${assigned.vehicle_index+1}.${assigned.order.indexOf(p.id)}`:assigned.order.indexOf(p.id)):result?(result.order.indexOf(p.id)<0?'·':result.order.indexOf(p.id)):i;
    const marker=L.marker([p.lat,p.lng],{icon:icon(seq,i===0||p===state.currentPosition,assigned?.color),draggable:!busy,keyboard:true,title:`${p.name} — drag to move or press Enter to edit`,alt:p.name}).addTo(map);
    const label=node('span','',p.name);marker.bindTooltip(label,{direction:'top',offset:[0,-12]});
    marker.on('click',()=>{if(!busy)openEditor(p.id);});
    marker.on('dragend',()=>{const pos=marker.getLatLng();p.lat=Number(pos.lat.toFixed(6));p.lng=Number(pos.lng.toFixed(6));p.address='';dirty(`${p.name} moved. Optimize to refresh.`);});
    markers.set(p.id,marker);
  });
}
function fit(){map.invalidateSize({pan:false,animate:false});map.fitBounds(L.latLngBounds([state.depot,...state.stops,...(state.currentMode&&state.currentPosition?[state.currentPosition]:[])].map(p=>[p.lat,p.lng])),{padding:[55,60],maxZoom:14,animate:false});}
function openEditor(id=null,latlng=null){
  if(busy)return;adding=id===null;editingId=id;
  if(adding&&state.stops.length>=10){toast('A route supports up to 10 delivery stops. Remove a stop first.');return;}
  const p=id?pointById(id):{name:`Delivery ${state.stops.length+1}`,lat:latlng?.lat??map.getCenter().lat,lng:latlng?.lng??map.getCenter().lng};
  $('dialog-title').textContent=adding?'Add delivery stop':id===state.depot.id?'Edit starting point':id===state.currentPosition?.id?'Edit current position':'Edit delivery stop';
  $('window-fields').hidden=id===state.depot.id||id===state.currentPosition?.id;$('window-toggle').checked=!!p.time_window;$('window-open').value=p.time_window?.opens||'09:00';$('window-close').value=p.time_window?.closes||'17:00';windowControls();
  $('demand-field').hidden=$('window-fields').hidden;$('location-demand').disabled=$('window-fields').hidden;$('location-demand').value=String(p.demand??1);
  $('location-name').value=p.name;$('location-lat').value=p.lat.toFixed(6);$('location-lng').value=p.lng.toFixed(6);
  resetSearch();selectedAddress=p.address||'';locationReady=!adding||latlng!==null;
  $('location-search').value=p.address||'';$('manual-location').open=false;
  showSelected(selectedAddress||(!adding?'Current map pin. Search above to choose a new location.':latlng?'Using the pin you placed on the map.':''));
  $('delete-stop').hidden=adding||id===state.depot.id||id===state.currentPosition?.id;$('delete-stop').disabled=state.stops.length<=2;
  $('delete-stop').title=state.stops.length<=2?'Keep at least two stops':'';$('location-dialog').showModal();$('location-search').focus();
}
$('location-form').onsubmit=e=>{e.preventDefault();if(searchNeedsSelection||!locationReady){$('location-search').setCustomValidity('Choose a matching location, or enter coordinates below.');$('location-search').reportValidity();return;}const name=$('location-name').value.trim();if(!name){$('location-name').setCustomValidity('Enter a location name.');$('location-name').reportValidity();return;}
  const windowEnabled=!$('window-fields').hidden&&$('window-toggle').checked;
  if(windowEnabled&&$('window-open').value>$('window-close').value){$('window-close').setCustomValidity('The closing time must be on or after the opening time on the same day.');$('window-close').reportValidity();return;}
  const p={demand:$('demand-field').hidden?0:Number($('location-demand').value),time_window:windowEnabled?{opens:$('window-open').value,closes:$('window-close').value}:null,name,lat:Number($('location-lat').value),lng:Number($('location-lng').value),address:selectedAddress};
  if(adding){state.stops.push({id:crypto.randomUUID(),...p});}else{Object.assign(pointById(editingId),p);}
  $('location-dialog').close();dirty();fit();};
function windowControls(){['window-open','window-close'].forEach(id=>{$(id).disabled=!$('window-toggle').checked;$(id).required=$('window-toggle').checked;$(id).setCustomValidity('');});}
$('window-toggle').onchange=windowControls;['window-open','window-close'].forEach(id=>$(id).oninput=()=>$('window-close').setCustomValidity(''));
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
  try{const response=await apiFetch(`/api/places?${new URLSearchParams({q:query})}`,{signal:controller.signal});const data=await response.json();if(version!==searchVersion||!$('location-dialog').open)return;if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Place search failed. Please try again.');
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
$('delete-stop').onclick=()=>{state.stops=state.stops.filter(p=>p.id!==editingId);state.completedStopIds=state.completedStopIds.filter(id=>id!==editingId);$('location-dialog').close();dirty();};
$('depot-btn').onclick=$('edit-depot').onclick=()=>openEditor(state.depot.id);$('add-btn').onclick=()=>openEditor();$('fit-btn').onclick=fit;
function setPlacement(value){placement=value;$('current-map-btn').textContent=value==='current'?'Cancel placing':'Set on map';$('map-add-btn').classList.toggle('active',value);$('map-add-btn').textContent=value===true?'Cancel placing':'+ Place a stop';$('map').style.cursor=value?'crosshair':'';}
$('map-add-btn').onclick=()=>{setPlacement(!placement);if(placement)toast('Click the map to place a new delivery stop.');};
map.on('click',e=>{if(placement&&!busy){const current=placement==='current';setPlacement(false);if(current)setCurrentPosition(e.latlng.lat,e.latlng.lng);else openEditor(null,e.latlng);}});
function setCurrentPosition(lat,lng){state.currentPosition={id:'current-position',name:'Current position',lat:Number(lat.toFixed(6)),lng:Number(lng.toFixed(6))};state.currentMode=true;const now=new Date();state.startTime=`${String(now.getHours()).padStart(2,'0')}:${String(now.getMinutes()).padStart(2,'0')}`;dirty('Current position set. Mark delivered stops, check departure time, then optimize.');fit();}
$('current-toggle').onchange=e=>{state.currentMode=e.target.checked;dirty('Starting mode changed. Optimize to refresh.');};
$('current-map-btn').onclick=()=>{setPlacement(placement==='current'?false:'current');if(placement)toast('Click a drivable road for your current position.');};
$('gps-btn').onclick=()=>{if(!navigator.geolocation){toast('Location access is unavailable. Set your current position on the map.');return;}$('gps-btn').disabled=true;navigator.geolocation.getCurrentPosition(position=>{$('gps-btn').disabled=false;setCurrentPosition(position.coords.latitude,position.coords.longitude);},error=>{$('gps-btn').disabled=false;toast(`Location unavailable: ${error.message}. Set your position on the map.`);},{enableHighAccuracy:true,timeout:15000,maximumAge:0});};
$('return-toggle').onchange=e=>{state.returnToDepot=e.target.checked;dirty('Trip type changed. Optimize to refresh.');};
$('service-time').onchange=e=>{state.serviceMinutes=Number(e.target.value);dirty('Stop time changed. Optimize to refresh.');};
$('start-time').onchange=e=>{if(!e.target.value){e.target.value=state.startTime;return;}state.startTime=e.target.value;dirty('Departure time changed. Optimize to refresh arrival times and windows.');};
$('reset-btn').onclick=()=>{state=structuredClone(sample);setPlacement(false);dirty('Sample route loaded. Ready to optimize.');fit();optimize();};
function setBusy(value){
  busy=value;document.body.classList.toggle('busy',value);
  ['optimize-btn','reset-btn','depot-btn','edit-depot','return-toggle','service-time','start-time','current-toggle','gps-btn','current-map-btn','fleet-count','save-plan-btn','load-plan-btn','import-csv-btn'].forEach(id=>$(id).disabled=value);
  $('optimize-btn').querySelector('span').textContent=value?'Finding the fastest route…':'Optimize route';render();
}
function metric(id,value,unit){$(id).replaceChildren(document.createTextNode(value),node('small','',unit));}
function renderResult(){
  $('result-title').textContent='Your route is ready';$('result-badge').textContent=result.optimal?'Minimum driving verified':'Feasible · optimality unproven';$('result-badge').className='result-badge success';
  const comparison=DispatchRoutes.compare(state,result);
  if(result.total_seconds>=3600){metric('total-time',`${Math.floor(mins(result.total_seconds)/60)}h ${mins(result.total_seconds)%60}`,'min');}else{metric('total-time',mins(result.total_seconds),'min');}
  metric('distance',(result.distance_meters/1000).toFixed(1),'km');$('time-metric-label').textContent=result.vehicle_count>1?'Fleet finish (longest route)':'Total route time';
  metric('saved-time',comparison.feasible?mins(comparison.saved_seconds):'—','min');
  $('drive-detail').textContent=`${result.vehicle_count>1?'Fleet total: ':''}${duration(result.drive_seconds)} drive + ${result.remaining_stop_ids.length*state.serviceMinutes} min at stops${result.waiting_seconds?` + ${duration(result.waiting_seconds)} waiting`:''}`;
  $('saved-detail').textContent=comparison.feasible?`${Math.abs(comparison.saved_percent).toFixed(1)}% ${comparison.saved_percent<0?'more':'less'} driving time`:'Entered order misses a time window';
  $('result-note').textContent=`${result.vehicle_count>1?'Same vehicle assignments · ':''}Entered order: ${(comparison.drive_seconds/60).toFixed(1)} min driving${comparison.feasible?'':' (infeasible windows)'} · Optimized: ${(result.drive_seconds/60).toFixed(1)} min${comparison.waiting_seconds?` · Entered-order waiting: ${duration(comparison.waiting_seconds)}`:''}`;
  $('planner-status').className='';$('planner-status').textContent=result.optimal?'Minimum driving time verified for these road estimates and constraints.':'Feasible route. Search limit reached; optimality is unproven.';
  $('export-btn').disabled=false;$('print-btn').disabled=false;renderVehicleLegend();renderItinerary();
}
function renderItinerary(){
  $('itinerary').hidden=false;$('finish-time').textContent=`All finished by ${arrival(result.total_seconds)}`;$('itinerary-list').replaceChildren();
  const routes=result.vehicle_routes||[result];
  routes.forEach(route=>{
    const heading=node('div','vehicle-heading');heading.style.borderColor=route.color||'#f36340';heading.append(node('strong','',route.vehicle_name||'Vehicle 1'),node('span','',`${route.stop_count??route.remaining_stop_ids.length} stops · load ${route.load??0} / ${route.capacity??'unlimited'} · ${duration(route.drive_seconds)} driving${route.legs.length?` · finish ${arrival(route.total_seconds)}`:' · Idle'}`));$('itinerary-list').append(heading);
    if(!route.legs.length)return;
    const rows=[{id:route.order[0],seq:'⌂',time:0,description:result.current_position_mode?'Depart from current position':'Depart from depot'},...route.legs.map((leg,i)=>({id:leg.to_id,seq:leg.is_return?'⌂':i+1,time:leg.service_start_seconds,description:`${duration(leg.duration_seconds)} drive · ${(leg.distance_meters/1000).toFixed(1)} km${leg.is_return?' · Return to depot':` · ${state.serviceMinutes} min delivery · demand ${pointById(leg.to_id).demand??1}${leg.waiting_seconds?` · arrive ${arrival(leg.arrival_seconds)}, wait ${duration(leg.waiting_seconds)}`:''}`}`}))];
    rows.forEach(r=>{const row=node('div','itinerary-row');const badge=node('span','stop-number',r.seq);badge.style.color=route.color||'#f36340';row.append(badge);const details=node('div');details.append(node('strong','',pointById(r.id).name),node('p','',r.description));row.append(details,node('span','itinerary-time',arrival(r.time)));$('itinerary-list').append(row);});
  });
}
function renderVehicleLegend(){
  $('vehicle-legend').replaceChildren();if(!result||result.vehicle_count<2)return;
  result.vehicle_routes.forEach(route=>{const item=node('span');const swatch=node('span','vehicle-swatch');swatch.style.backgroundColor=route.color;item.append(swatch,document.createTextNode(`${route.vehicle_name} (${route.stop_count})`));$('vehicle-legend').append(item);});
}
function renderVehicleSettings(){
  $('fleet-count').value=String(state.vehicles.length);$('vehicle-settings').replaceChildren();
  state.vehicles.forEach((vehicle,i)=>{const row=node('div','vehicle-setting');const nameLabel=node('label','',`Vehicle ${i+1} name`),name=node('input');name.value=vehicle.name;name.maxLength=80;name.required=true;name.disabled=busy;name.onchange=()=>{if(!name.value.trim()){name.value=vehicle.name;toast('Each vehicle needs a name.');return;}vehicle.name=name.value.trim();dirty('Vehicle updated. Optimize to refresh.');};nameLabel.append(name);
    const capacityLabel=node('label','',`Capacity ${i+1}`),capacity=node('input');capacity.type='number';capacity.min='0';capacity.max='1000000';capacity.step='1';capacity.placeholder='Unlimited';capacity.value=vehicle.capacity??'';capacity.disabled=busy;capacity.onchange=()=>{if(!capacity.checkValidity()){capacity.reportValidity();capacity.value=vehicle.capacity??'';return;}vehicle.capacity=capacity.value===''?null:Number(capacity.value);dirty('Vehicle capacity changed. Optimize to refresh.');};capacityLabel.append(capacity);row.append(nameLabel,capacityLabel);$('vehicle-settings').append(row);});
}
$('fleet-count').onchange=e=>{state.vehicles=Array.from({length:Number(e.target.value)},(_,i)=>state.vehicles[i]||{id:`v${i+1}`,name:`Vehicle ${i+1}`,capacity:null});dirty('Fleet changed. Optimize to assign deliveries.');};
async function apiFetch(url,options={}){const key=$('api-key').value;const response=await fetch(url,{...options,headers:{...options.headers,...(key?{'X-API-Key':key}:{})}});return response;}
async function optimize(){
  if(busy)return;setPlacement(false);setBusy(true);$('planner-status').className='';$('planner-status').textContent='Fetching road times and solving the delivery order…';
  const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),90000);
  try{
    if(state.currentMode&&!state.currentPosition)throw Error('Set your current position using your location or the map first.');
    const response=await apiFetch('/api/optimize',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(DispatchPlans.payload(state)),signal:controller.signal});
    const data=await response.json();if(!response.ok)throw Error(DispatchPlans.errorMessage(data));
    result=data;if(routeLayer)map.removeLayer(routeLayer);routeLayer=L.geoJSON(result.geometry,{style:feature=>({color:feature?.properties?.color||'#f36340',weight:5,opacity:.9,lineCap:'round',lineJoin:'round'})}).addTo(map);
    routeLayer.bringToBack();map.invalidateSize({pan:false,animate:false});map.fitBounds(routeLayer.getBounds().extend(L.latLngBounds(result.matrix.ids.map(pointById).map(p=>[p.lat,p.lng]))),{padding:[55,60],animate:false});renderResult();
    const moved=result.snapped_locations.filter(p=>p.distance_meters>200);if(moved.length)toast(`${moved.length} pin${moved.length===1?' was':'s were'} snapped over 200 m to a drivable road.`);
  }catch(error){$('planner-status').className='error';$('planner-status').textContent=error.name==='AbortError'?'The request timed out. Try optimizing again.':error.message;toast($('planner-status').textContent);}
  finally{clearTimeout(timeout);setBusy(false);}
}
$('optimize-btn').onclick=optimize;
function renderExportLinks(){
  const route=result.vehicle_routes[Number($('export-vehicle').value)];
  [['google-links','google_maps'],['google-leg-links','google_maps_legs'],['apple-links','apple_maps']].forEach(([id,key])=>{$(id).replaceChildren(...route.exports[key].map(item=>{const link=node('a','',item.label+(item.cue?` · ${item.cue} ↗`:''));link.href=item.url;link.target='_blank';link.rel='noopener noreferrer';return link;}));});
  if(!route.legs.length)$('google-links').append(node('p','','No deliveries assigned to this vehicle.'));
}
$('export-btn').onclick=()=>{if(!result)return;$('export-vehicle').replaceChildren(...result.vehicle_routes.map((r,i)=>{const option=node('option','',r.vehicle_name);option.value=String(i);return option;}));$('export-vehicle').value='0';renderExportLinks();$('export-dialog').showModal();};
$('export-vehicle').onchange=renderExportLinks;
$('close-export').onclick=()=>$('export-dialog').close();
function download(format){if(!result)return;const url=URL.createObjectURL(new Blob([result.vehicle_routes[Number($('export-vehicle').value)].exports[format]],{type:format==='csv'?'text/csv;charset=utf-8':'application/gpx+xml;charset=utf-8'}));const link=node('a');link.href=url;link.download=`dispatch-vehicle-${Number($('export-vehicle').value)+1}.${format}`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);toast(`${format.toUpperCase()} exported.`);}
$('csv-btn').onclick=()=>download('csv');$('gpx-btn').onclick=()=>download('gpx');
let pendingPlan=null, importGeneration=0;
function downloadText(text,name,type){const url=URL.createObjectURL(new Blob([text],{type}));const link=node('a');link.href=url;link.download=name;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
async function checkedRequest(url,value){const response=await apiFetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});const data=await response.json();if(!response.ok)throw Error(DispatchPlans.errorMessage(data));return data;}
$('save-plan-btn').onclick=async()=>{try{const data=await checkedRequest('/api/plan/validate',DispatchPlans.file(state));downloadText(JSON.stringify(data,null,2),'dispatch-plan.json','application/json');toast('Plan saved. API key and cached results were excluded.');}catch(error){toast(error.message);}};
$('load-plan-btn').onclick=()=>{if(!busy)$('plan-file').click();};$('import-csv-btn').onclick=()=>{if(!busy)$('csv-file').click();};
async function previewFile(file,kind){
  const generation=++importGeneration;
  pendingPlan=null;$('apply-import').disabled=true;$('import-errors').textContent='Validating file…';$('import-preview').replaceChildren();$('import-dialog').showModal();
  try{if(file.size>100000)throw Error('File exceeds 100 KB.');const text=await file.text();let data;
    if(kind==='csv'){const imported=await checkedRequest('/api/import/csv',{csv:text});data=await checkedRequest('/api/plan/validate',{...DispatchPlans.file(state),plan:{...DispatchPlans.payload(state),stops:imported.stops,completed_stop_ids:[]}});}else{let parsed;try{parsed=JSON.parse(text);}catch{throw Error('Invalid JSON file.');}data=await checkedRequest('/api/plan/validate',parsed);}
    if(generation!==importGeneration||!$('import-dialog').open)return;
    pendingPlan=DispatchPlans.restore(data);$('import-errors').textContent='';$('import-preview').append(node('strong','',`${pendingPlan.stops.length} stops · ${pendingPlan.vehicles.length} vehicle(s)`),...pendingPlan.stops.map(p=>node('p','',`${p.name} · ${p.lat.toFixed(4)}, ${p.lng.toFixed(4)} · demand ${p.demand}`)));$('apply-import').disabled=false;
  }catch(error){if(generation===importGeneration&&$('import-dialog').open)$('import-errors').textContent=error.message;}
}
$('plan-file').onchange=e=>{const file=e.target.files[0];if(file)previewFile(file,'json');e.target.value='';};$('csv-file').onchange=e=>{const file=e.target.files[0];if(file)previewFile(file,'csv');e.target.value='';};
$('import-dialog').addEventListener('close',()=>{importGeneration++;pendingPlan=null;});$('close-import').onclick=()=>$('import-dialog').close();$('apply-import').onclick=()=>{if(!pendingPlan||busy)return;state=pendingPlan;pendingPlan=null;$('import-dialog').close();setPlacement(false);dirty('Plan loaded. Optimize to fetch current road estimates.');fit();};
$('print-btn').onclick=()=>{if(!result)return;$('print-frame').srcdoc=result.driver_sheet_html;$('print-dialog').showModal();};$('close-print').onclick=()=>$('print-dialog').close();$('print-now').onclick=()=>{$('print-frame').contentWindow.focus();$('print-frame').contentWindow.print();};
render();fit();optimize();
