'use strict';
const $ = id => document.getElementById(id);
const recorded = JSON.parse($('sample-data').textContent);
const sample = DispatchPlans.restore({version:1,plan:recorded.plan});
let state = structuredClone(sample), result = null, editingId = null, adding = false, busy = false, placement = false, toastTimer;
let searchTimer, searchController, searchVersion=0, suggestions=[], activeSuggestion=-1, searchNeedsSelection=false, selectedAddress='', locationReady=true, editingVehicle=null;
try {
  const saved = JSON.parse(localStorage.getItem('dispatch-route-v1'));
  const restored=DispatchPlans.restoreLocal(saved,sample);if(restored)state=restored;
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
let markers = new Map(), routeLayer = null, vehicleFormReady=false;
const pointById = id => [state.depot,...state.stops,state.currentPosition,...state.vehicles.map(v=>v.start_location)].filter(Boolean).find(p=>p.id===id);
const node = (tag, cls, text) => {const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e;};
const mins = seconds => Math.round(seconds/60);
function duration(seconds){const m=mins(seconds);return m>=60?`${Math.floor(m/60)}h ${m%60}m`:`${m} min`;}
function arrival(seconds){const [h,m]=state.startTime.split(':').map(Number);const total=h*60+m+Math.round(seconds/60);const day=Math.floor(total/1440);return `${String(Math.floor(total/60)%24).padStart(2,'0')}:${String(total%60).padStart(2,'0')}${day?` (+${day}d)`:''}`;}
function toast(text){clearTimeout(toastTimer);$('toast').textContent=text;$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,4500);}
function save(){try{localStorage.setItem('dispatch-route-v1',JSON.stringify(state));}catch{}}
function dirty(message='Stops updated. Optimize again to refresh the route.', keepVehicleForm=false){
  if(!keepVehicleForm)vehicleFormReady=false;renderConstraintIssues([]);
  result=null;renderVehicleLegend();if(routeLayer){map.removeLayer(routeLayer);routeLayer=null;}
  $('total-time').innerHTML='—<small>min</small>';$('distance').innerHTML='—<small>km</small>';$('saved-time').innerHTML='—<small>min</small>';
  $('result-title').textContent='Ready when you are';$('result-badge').className='result-badge';$('result-badge').textContent=`${state.stops.length} delivery stops`;
  $('drive-detail').textContent='Including time at stops';$('saved-detail').textContent='Compared with entered order';$('result-note').textContent=message;
  $('print-btn').disabled=true;$('print-dialog')?.close();$('itinerary').hidden=true;$('export-dialog')?.close();$('export-btn').disabled=true;$('planner-status').className='';$('planner-status').textContent=message;save();render();
}
function reorderStops(fromId,toId){
  state.stops=DispatchRoutes.reorder(state.stops,fromId,toId);save();
  if(result?.vehicle_routes.some(r=>r.breaks?.length)){dirty('Entered order changed. Optimize again to verify the comparison against mandatory breaks.');return;}if(result){renderResult();render();$('planner-status').textContent=`Entered order changed. Comparison updated from the same ${result.cached_sample?'cached sample ':''}road matrix.`;}else dirty('Entered order changed. Optimize to compare road costs.');
}
function icon(number,depot,color='#f36340'){return L.divIcon({className:'delivery-marker',html:`<div class="pin ${depot?'depot-pin':''}" style="${depot?'':`background:${color}`}">${depot?'⌂':number}</div>`,iconSize:[35,35],iconAnchor:[17,17]});}
function render(){
  document.querySelector('.map-header > span').textContent=result?'Pins show visit order · Drag to move':'Drag pins to move stops';
  $('vehicle-count').textContent=String(state.vehicles?.length||1);$('vehicle-count-label').textContent=`${state.vehicles?.length||1} ${(state.vehicles?.length||1)===1?'vehicle':'vehicles'}`;
  if(!result){$('result-badge').textContent=`${state.stops.filter(p=>!state.currentMode||!state.completedStopIds.includes(p.id)).length} delivery stops`;$('time-metric-label').textContent=state.vehicles.length>1?'Fleet finish (longest route)':'Total route time';}
  $('stop-count').textContent=`${state.stops.length} stops`;$('depot-btn').textContent=state.depot.name;$('depot-coords').textContent=`${state.depot.lat.toFixed(4)}, ${state.depot.lng.toFixed(4)}`;
  $('lock-assignments').disabled=busy||!result;$('unlock-assignments').disabled=busy||!state.stops.some(p=>p.locked_vehicle_id!=null);
  renderVehicleSettings();$('objective').value=state.objective||'total_driving';
  $('return-toggle').checked=state.returnToDepot;if(!$('service-time').querySelector(`option[value="${state.serviceMinutes}"]`)){const option=node('option','',`${state.serviceMinutes} minutes`);option.value=String(state.serviceMinutes);$('service-time').append(option);}$('service-time').value=String(state.serviceMinutes);$('start-time').value=state.startTime;
  $('current-toggle').checked=!!state.currentMode;
  $('current-label').textContent=state.currentPosition?`Current position: ${state.currentPosition.lat.toFixed(4)}, ${state.currentPosition.lng.toFixed(4)}${state.currentMode?' · Check delivered stops in the list.':''}`:'No current position set. Use your location or set it on the map.';
  $('add-btn').disabled=busy||state.stops.length>=DispatchPlans.MAX_STOPS;$('map-add-btn').disabled=busy||state.stops.length>=DispatchPlans.MAX_STOPS;
  $('add-btn').lastChild.textContent=state.stops.length>=DispatchPlans.MAX_STOPS?' 25-stop limit reached':' Add delivery stop';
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
    if(state.currentMode||state.fleetContinuation){const delivered=node('input');delivered.type='checkbox';delivered.checked=state.completedStopIds.includes(p.id);delivered.disabled=busy;delivered.setAttribute('aria-label',`Delivered ${p.name}`);delivered.onchange=()=>{state.completedStopIds=delivered.checked?[...state.completedStopIds,p.id]:state.completedStopIds.filter(id=>id!==p.id);dirty('Remaining deliveries changed. Reoptimize from current position.');};li.append(delivered);li.classList.toggle('completed',delivered.checked);}
    const edit=node('button','stop-edit');edit.type='button';edit.disabled=busy;edit.setAttribute('aria-label',`Edit ${p.name}`);
    edit.append(node('strong','',p.name),node('span','',(p.address||`${p.lat.toFixed(4)}, ${p.lng.toFixed(4)}`)+(p.time_window?` · ${p.time_window.opens}–${p.time_window.closes}`:'')+(p.locked_vehicle_id?` · Locked: ${state.vehicles.find(v=>v.id===p.locked_vehicle_id)?.name||p.locked_vehicle_id}`:'')));edit.onclick=()=>openEditor(p.id);li.append(edit);
    const move=node('div','move-buttons');
    [-1,1].forEach(d=>{const b=node('button','',d===-1?'⌃':'⌄');b.disabled=busy||(d===-1?i===0:i===state.stops.length-1);b.setAttribute('aria-label',`Move ${p.name} ${d===-1?'up':'down'}`);b.onclick=()=>{reorderStops(p.id,state.stops[i+d].id);};move.append(b);});li.append(move);$('stop-list').append(li);
  });
  markers.forEach(m=>map.removeLayer(m));markers.clear();
  [state.depot,...state.stops,...state.vehicles.map(v=>v.start_location).filter(Boolean),...(state.currentMode&&state.currentPosition?[state.currentPosition]:[])].forEach((p,i)=>{
    const assigned=result?.vehicle_routes?.find(r=>r.remaining_stop_ids.includes(p.id)||r.order[0]===p.id);
    const seq=(state.currentMode||state.fleetContinuation)&&state.completedStopIds.includes(p.id)?'✓':assigned?(result.vehicle_count>1?`${assigned.vehicle_index+1}.${assigned.order.indexOf(p.id)}`:assigned.order.indexOf(p.id)):result?(result.order.indexOf(p.id)<0?'·':result.order.indexOf(p.id)):i;
    const marker=L.marker([p.lat,p.lng],{icon:icon(seq,i===0||p===state.currentPosition||state.vehicles.some(v=>v.start_location?.id===p.id),assigned?.color),draggable:!busy,keyboard:true,title:`${p.name} — drag to move or press Enter to edit`,alt:p.name}).addTo(map);
    const label=node('span','',p.name);marker.bindTooltip(label,{direction:'top',offset:[0,-12]});
    marker.on('click',()=>{if(!busy)openEditor(p.id,null,state.vehicles.find(v=>v.start_location?.id===p.id)?.id||null);});
    marker.on('dragend',()=>{const pos=marker.getLatLng();p.lat=Number(pos.lat.toFixed(6));p.lng=Number(pos.lng.toFixed(6));p.address='';dirty(`${p.name} moved. Optimize to refresh.`);});
    markers.set(p.id,marker);
  });
}
function fit(){map.invalidateSize({pan:false,animate:false});map.fitBounds(L.latLngBounds([state.depot,...state.stops,...state.vehicles.map(v=>v.start_location).filter(Boolean),...(state.currentMode&&state.currentPosition?[state.currentPosition]:[])].map(p=>[p.lat,p.lng])),{padding:[55,60],maxZoom:14,animate:false});}
function openEditor(id=null,latlng=null,vehicleId=null){
  if(busy)return;editingVehicle=vehicleId;adding=id===null&&!vehicleId;editingId=id;
  if(adding&&state.stops.length>=DispatchPlans.MAX_STOPS){toast('A route supports up to 25 delivery stops. Remove a stop first.');return;}
  const vehicleStart=vehicleId?state.vehicles.find(v=>v.id===vehicleId):null;
  const p=vehicleStart?(vehicleStart.start_location||{...state.depot,name:`${vehicleStart.name} start`}):id?pointById(id):{name:`Delivery ${state.stops.length+1}`,lat:latlng?.lat??map.getCenter().lat,lng:latlng?.lng??map.getCenter().lng};
  $('dialog-title').textContent=vehicleStart?'Set vehicle starting location':adding?'Add delivery stop':id===state.depot.id?'Edit starting point':id===state.currentPosition?.id?'Edit current position':'Edit delivery stop';
  $('window-fields').hidden=!!vehicleStart||id===state.depot.id||id===state.currentPosition?.id;$('window-toggle').checked=!!p.time_window;$('window-open').value=p.time_window?.opens||'09:00';$('window-close').value=p.time_window?.closes||'17:00';windowControls();
  $('demand-field').hidden=$('window-fields').hidden;$('location-demand').disabled=$('window-fields').hidden;$('location-demand').value=String(p.demand??1);
  $('assignment-field').hidden=$('window-fields').hidden;$('locked-vehicle').replaceChildren();const unlocked=node('option','','Automatic assignment');unlocked.value='';$('locked-vehicle').append(unlocked);state.vehicles.forEach(v=>{const option=node('option','',`Locked to ${v.name}`);option.value=v.id;$('locked-vehicle').append(option);});$('locked-vehicle').value=p.locked_vehicle_id||'';
  $('delivery-notes').value=p.delivery_notes||'';$('stop-service').value=p.service_minutes??'';$('location-name').value=p.name;$('location-lat').value=p.lat.toFixed(6);$('location-lng').value=p.lng.toFixed(6);
  resetSearch();selectedAddress=p.address||'';locationReady=!adding||latlng!==null;
  $('location-search').value=p.address||'';$('manual-location').open=false;
  showSelected(selectedAddress||(!adding?'Current map pin. Search above to choose a new location.':latlng?'Using the pin you placed on the map.':''));
  $('delete-stop').hidden=!!vehicleStart||adding||id===state.depot.id||id===state.currentPosition?.id;$('delete-stop').disabled=state.stops.length<=2;
  $('delete-stop').title=state.stops.length<=2?'Keep at least two stops':'';$('location-dialog').showModal();$('location-search').focus();
}
$('location-form').onsubmit=e=>{e.preventDefault();if(searchNeedsSelection||!locationReady){$('location-search').setCustomValidity('Choose a matching location, or enter coordinates below.');$('location-search').reportValidity();return;}const name=$('location-name').value.trim();if(!name){$('location-name').setCustomValidity('Enter a location name.');$('location-name').reportValidity();return;}
  const windowEnabled=!$('window-fields').hidden&&$('window-toggle').checked;
  if(windowEnabled&&$('window-open').value>$('window-close').value){$('window-close').setCustomValidity('The closing time must be on or after the opening time on the same day.');$('window-close').reportValidity();return;}
  const p={locked_vehicle_id:$('assignment-field').hidden?null:($('locked-vehicle').value||null),delivery_notes:$('delivery-notes').value.trim(),service_minutes:$('stop-service').value===''?null:Number($('stop-service').value),demand:$('demand-field').hidden?0:Number($('location-demand').value),time_window:windowEnabled?{opens:$('window-open').value,closes:$('window-close').value}:null,name,lat:Number($('location-lat').value),lng:Number($('location-lng').value),address:selectedAddress};
  if(editingVehicle){state.vehicles.find(v=>v.id===editingVehicle).start_location={id:`start-${editingVehicle}`, ...p,time_window:null,service_minutes:null};state.currentMode=false;state.currentPosition=null;state.fleetContinuation=state.completedStopIds.length>0;}else if(adding){state.stops.push({id:crypto.randomUUID(),...p});}else{Object.assign(pointById(editingId),p);}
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
function setCurrentPosition(lat,lng){state.currentPosition={id:'current-position',name:'Current position',lat:Number(lat.toFixed(6)),lng:Number(lng.toFixed(6))};state.currentMode=true;state.vehicles.forEach(v=>delete v.start_location);const now=new Date();state.startTime=`${String(now.getHours()).padStart(2,'0')}:${String(now.getMinutes()).padStart(2,'0')}`;dirty('Current position set. Mark delivered stops, check departure time, then optimize.');fit();}
$('current-toggle').onchange=e=>{state.currentMode=e.target.checked;state.fleetContinuation=false;if(state.currentMode)state.vehicles.forEach(v=>delete v.start_location);dirty('Starting mode changed. Optimize to refresh.');};
$('current-map-btn').onclick=()=>{setPlacement(placement==='current'?false:'current');if(placement)toast('Click a drivable road for your current position.');};
$('gps-btn').onclick=()=>{if(!navigator.geolocation){toast('Location access is unavailable. Set your current position on the map.');return;}$('gps-btn').disabled=true;navigator.geolocation.getCurrentPosition(position=>{$('gps-btn').disabled=false;setCurrentPosition(position.coords.latitude,position.coords.longitude);},error=>{$('gps-btn').disabled=false;toast(`Location unavailable: ${error.message}. Set your position on the map.`);},{enableHighAccuracy:true,timeout:15000,maximumAge:0});};
$('return-toggle').onchange=e=>{state.returnToDepot=e.target.checked;dirty('Trip type changed. Optimize to refresh.');};
$('service-time').onchange=e=>{state.serviceMinutes=Number(e.target.value);dirty('Stop time changed. Optimize to refresh.');};
$('start-time').onchange=e=>{if(!e.target.value){e.target.value=state.startTime;return;}state.startTime=e.target.value;dirty('Departure time changed. Optimize to refresh arrival times and windows.');};
$('reset-btn').onclick=()=>{state=structuredClone(sample);setPlacement(false);dirty('Sample route loaded.');showRecordedSample();optimize();};
function setBusy(value){
  busy=value;document.body.classList.toggle('busy',value);document.querySelector('.result-card').classList.toggle('loading',value&&!result);document.querySelector('.result-card').setAttribute('aria-busy',String(value));
  ['optimize-btn','reset-btn','depot-btn','edit-depot','return-toggle','service-time','start-time','current-toggle','gps-btn','current-map-btn','fleet-count','objective','library-btn','save-plan-btn','load-plan-btn','import-csv-btn'].forEach(id=>$(id).disabled=value);
  $('optimize-btn').querySelector('span').textContent=value?'Finding the fastest route…':'Optimize route';render();$('export-btn').disabled=!result||(value&&!result.cached_sample);$('print-btn').disabled=!result||(value&&!result.cached_sample);
}
function metric(id,value,unit){$(id).replaceChildren(document.createTextNode(value),node('small','',unit));}
function renderResult(){
  $('result-title').textContent=result.cached_sample?'Recorded Chicago route':'Your route is ready';$('result-badge').textContent=result.cached_sample?'Cached sample · previously verified':result.optimal?(result.optimality_label||'Minimum driving verified'):'Feasible · optimality unproven';$('result-badge').className='result-badge success';
  const comparison=DispatchRoutes.compare(state,result);
  if(result.total_seconds>=3600){metric('total-time',`${Math.floor(mins(result.total_seconds)/60)}h ${mins(result.total_seconds)%60}`,'min');}else{metric('total-time',mins(result.total_seconds),'min');}
  metric('distance',(result.distance_meters/1000).toFixed(1),'km');$('time-metric-label').textContent=result.vehicle_count>1?'Fleet finish (longest route)':'Total route time';
  metric('saved-time',comparison.feasible?mins(comparison.saved_seconds):'—','min');
  $('drive-detail').textContent=`${result.vehicle_count>1?'Fleet total: ':''}${duration(result.drive_seconds)} drive + ${Math.round(result.vehicle_routes.reduce((sum,r)=>sum+r.legs.reduce((n,l)=>n+(l.is_return?0:(pointById(l.to_id).service_minutes??state.serviceMinutes)*60),0),0)/60)} min at stops${result.break_seconds?` + ${duration(result.break_seconds)} breaks`:''}${result.waiting_seconds?` + ${duration(result.waiting_seconds)} waiting`:''}`;
  $('saved-detail').textContent=comparison.feasible?`${Math.abs(comparison.saved_percent).toFixed(1)}% ${comparison.saved_percent<0?'more':'less'} driving time`:'Entered order misses a time window';
  $('result-note').textContent=`${result.vehicle_count>1?'Same vehicle assignments · ':''}Entered order: ${(comparison.drive_seconds/60).toFixed(1)} min driving${comparison.feasible?'':' (infeasible windows)'} · Optimized: ${(result.drive_seconds/60).toFixed(1)} min${comparison.waiting_seconds?` · Entered-order waiting: ${duration(comparison.waiting_seconds)}`:''}`;
  if(result.cached_sample)$('result-note').textContent+=' · Cached road data, not live';
  $('planner-status').className='';$('planner-status').textContent=result.cached_sample?`Cached sample captured ${result.captured_at.slice(0,10)}. Not a live result.`:result.optimal?`${result.optimality_label||'Minimum driving verified'} for these road estimates and constraints.`:'Feasible route. Search limit reached; optimality is unproven.';
  $('export-btn').disabled=false;$('print-btn').disabled=false;renderVehicleLegend();renderItinerary();
}
function renderItinerary(){
  $('itinerary').hidden=false;$('finish-time').textContent=`All finished by ${arrival(result.total_seconds)}`;$('itinerary-list').replaceChildren();
  const routes=result.vehicle_routes||[result];
  routes.forEach(route=>{
    const heading=node('div','vehicle-heading');heading.style.borderColor=route.color||'#f36340';heading.append(node('strong','',route.vehicle_name||'Vehicle 1'),node('span','',`${route.stop_count??route.remaining_stop_ids.length} stops · load ${route.load??0} / ${route.capacity??'unlimited'} · ${duration(route.drive_seconds)} driving${route.legs.length?` · finish ${arrival(route.total_seconds)}`:' · Idle'}`));$('itinerary-list').append(heading);
    (route.breaks||[]).forEach(rest=>$('itinerary-list').append(node('p','driver-break',`Planned rest ${arrival(rest.start_seconds)}–${arrival(rest.end_seconds)} · ${duration(rest.duration_seconds)} · Rest location not specified.`)));if(!route.legs.length)return;
    const rows=[{id:route.order[0],seq:'⌂',time:0,description:result.current_position_mode?'Depart from current position':route.order[0]===state.depot.id?'Depart from depot':'Depart from vehicle starting point'},...route.legs.map((leg,i)=>({id:leg.to_id,seq:leg.is_return?'⌂':i+1,time:leg.service_start_seconds,description:`${duration(leg.duration_seconds)} drive · ${(leg.distance_meters/1000).toFixed(1)} km${leg.is_return?' · Return to depot':` · ${pointById(leg.to_id).service_minutes??state.serviceMinutes} min delivery · demand ${pointById(leg.to_id).demand??1}${leg.waiting_seconds?` · arrive ${arrival(leg.arrival_seconds)}, wait ${duration(leg.waiting_seconds)}`:''}`}`}))];
    rows.forEach(r=>{const row=node('div','itinerary-row');const badge=node('span','stop-number',r.seq);badge.style.color=route.color||'#f36340';row.append(badge);const details=node('div');details.append(node('strong','',pointById(r.id).name),node('p','',r.description));row.append(details,node('span','itinerary-time',arrival(r.time)));$('itinerary-list').append(row);});
  });
}
function renderVehicleLegend(){
  $('vehicle-legend').replaceChildren();if(!result||result.vehicle_count<2)return;
  result.vehicle_routes.forEach(route=>{const item=node('span');const swatch=node('span','vehicle-swatch');swatch.style.backgroundColor=route.color;item.append(swatch,document.createTextNode(`${route.vehicle_name} (${route.stop_count})`));$('vehicle-legend').append(item);});
}
function renderVehicleSettings(){
  $('fleet-count').value=String(state.vehicles.length);
  if(vehicleFormReady&&$('vehicle-settings').children.length===state.vehicles.length){$('vehicle-settings').querySelectorAll('input,button,select').forEach(input=>input.disabled=busy);return;}vehicleFormReady=true;
  $('vehicle-settings').replaceChildren();
  state.vehicles.forEach((vehicle,i)=>{const row=node('div','vehicle-setting');row.dataset.vehicleId=vehicle.id;row.setAttribute('role','group');row.setAttribute('aria-label',vehicle.name);const nameLabel=node('label','',`Vehicle ${i+1} name`),name=node('input');name.value=vehicle.name;name.maxLength=80;name.dataset.setting='name';name.required=true;name.disabled=busy;name.oninput=()=>{if(!name.value.trim()){name.value=vehicle.name;toast('Each vehicle needs a name.');return;}vehicle.name=name.value.trim();dirty('Vehicle updated. Optimize to refresh.',true);};nameLabel.append(name);
    const capacityLabel=node('label','',`Capacity ${i+1}`),capacity=node('input');capacity.dataset.setting='capacity';capacity.type='number';capacity.min='0';capacity.max='1000000';capacity.step='1';capacity.placeholder='Unlimited';capacity.value=vehicle.capacity??'';capacity.disabled=busy;capacity.oninput=()=>{if(!capacity.checkValidity()){capacity.reportValidity();capacity.value=vehicle.capacity??'';return;}vehicle.capacity=capacity.value===''?null:Number(capacity.value);dirty('Vehicle capacity changed. Optimize to refresh.',true);};capacityLabel.append(capacity);row.append(nameLabel,capacityLabel);const endpoint=node('div','vehicle-endpoint');endpoint.append(node('p','',vehicle.start_location?`Start: ${vehicle.start_location.name} (${vehicle.start_location.lat.toFixed(4)}, ${vehicle.start_location.lng.toFixed(4)})`:'Starts at the shared depot / current position'));
    const start=node('button','button secondary','Search starting location');start.type='button';start.disabled=busy;start.onclick=()=>openEditor(null,null,vehicle.id);const shared=node('button','button secondary','Use shared start');shared.type='button';shared.disabled=busy;shared.onclick=()=>{delete vehicle.start_location;dirty('Vehicle start reset. Optimize to refresh.');};endpoint.append(start,shared);row.append(endpoint);
    const breakLabel=node('label','switch-label'),enabled=node('input');enabled.dataset.setting='breakEnabled';enabled.type='checkbox';enabled.checked=!!vehicle.driver_break;enabled.disabled=busy;breakLabel.append(enabled,document.createTextNode('Mandatory driver break'));const fields=node('div','break-fields');fields.hidden=!enabled.checked;
    const opens=node('input'),closes=node('input'),minutes=node('input');opens.dataset.setting='opens';closes.dataset.setting='closes';minutes.dataset.setting='minutes';opens.type=closes.type='time';opens.value=vehicle.driver_break?.opens||'12:00';closes.value=vehicle.driver_break?.closes||'13:00';minutes.type='number';minutes.min='1';minutes.max='120';minutes.step='1';minutes.value=vehicle.driver_break?.duration_minutes||'30';
    [[opens,'Break opens'],[closes,'Break ends by'],[minutes,'Break minutes']].forEach(([input,title])=>{const label=node('label','',title);input.setAttribute('aria-label',`${vehicle.name} ${title}`);input.disabled=busy;label.append(input);fields.append(label);});
    const updateBreak=()=>{if(!enabled.checked){delete vehicle.driver_break;}else{if(!opens.value||!closes.value||!minutes.checkValidity()){toast('Break settings were not saved. Enter valid times and 1–120 minutes.');opens.value=vehicle.driver_break?.opens||'12:00';closes.value=vehicle.driver_break?.closes||'13:00';minutes.value=vehicle.driver_break?.duration_minutes||'30';return;}vehicle.driver_break={opens:opens.value,closes:closes.value,duration_minutes:Number(minutes.value)};}fields.hidden=!enabled.checked;dirty('Driver break changed. Optimize to validate its window.',true);};enabled.onchange=updateBreak;[opens,closes,minutes].forEach(input=>input.onchange=updateBreak);minutes.oninput=()=>{if(minutes.value!==''&&minutes.checkValidity())updateBreak();};row.append(breakLabel,fields);$('vehicle-settings').append(row);});
}
$('objective').onchange=e=>{state.objective=e.target.value;dirty('Optimization goal changed. Optimize to compare routes.');};
$('fleet-count').onchange=e=>{try{state.vehicles=DispatchPlans.resizeFleet(state,Number(e.target.value));dirty('Fleet changed. Optimize to assign deliveries.');}catch(error){e.target.value=String(state.vehicles.length);toast(error.message);}};
$('lock-assignments').onclick=()=>{if(busy)return;try{state.stops=DispatchPlans.lockAssignments(state.stops,result);dirty('Current assignments locked. Optimize to refresh; visit order may change.');}catch(error){toast(error.message);}};
$('unlock-assignments').onclick=()=>{if(busy)return;state.stops=state.stops.map(p=>{const copy={...p};delete copy.locked_vehicle_id;return copy;});dirty('All assignment locks removed. Optimize to reassign deliveries.');};
async function apiFetch(url,options={}){const key=$('api-key').value;const response=await fetch(url,{...options,headers:{...options.headers,...(key?{'X-API-Key':key}:{})}});return response;}
function commitVehicleSettings(){
  $('vehicle-settings').querySelectorAll('.vehicle-setting').forEach(row=>{const v=state.vehicles.find(v=>v.id===row.dataset.vehicleId);if(!v)return;const read=name=>row.querySelector(`[data-setting="${name}"]`);const fields=Object.fromEntries(['name','capacity','opens','closes','minutes'].map(name=>[name,read(name).value]));fields.breakEnabled=read('breakEnabled').checked;Object.assign(v,DispatchPlans.vehicleDraft(v,fields));if(!fields.breakEnabled)delete v.driver_break;});
}
function renderConstraintIssues(issues){
  const panel=$('constraint-errors');panel.replaceChildren();panel.hidden=!issues.length;if(!issues.length)return;
  panel.append(node('h3','','Review these constraints'),node('p','','No deliveries were dropped or constraints changed. Suggestions need your review.'));
  issues.forEach(issue=>{const item=node('div','constraint-issue');item.append(node('strong','',issue.message));(issue.suggestions||[]).forEach(text=>item.append(node('p','',text)));
    if(issue.stop_ids?.length<=2)issue.stop_ids.forEach(id=>{const stop=state.stops.find(p=>p.id===id);if(!stop)return;const button=node('button','button secondary',`Edit ${stop.name}`);button.onclick=()=>openEditor(id);item.append(button);});
    if(issue.vehicle_ids?.length){const button=node('button','button secondary','Review vehicles');button.onclick=()=>{$('fleet-options').open=true;$('fleet-options').scrollIntoView({block:'center',behavior:'smooth'});};item.append(button);}panel.append(item);
  });
}
async function optimize(){
  if(busy)return;renderConstraintIssues([]);try{commitVehicleSettings();save();}catch(error){$('planner-status').className='error';$('planner-status').textContent=error.message;toast(error.message);return;}if(!navigator.onLine){$('planner-status').className='error';$('planner-status').textContent='Offline: reconnect to request real road times. Your saved driver run remains available.';toast($('planner-status').textContent);return;}setPlacement(false);setBusy(true);$('planner-status').className='';$('planner-status').textContent='Fetching road times and solving the delivery order…';
  const controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),90000);const waking=setTimeout(()=>{$('planner-status').textContent='Waking up the server… The free demo may take about a minute. '+(result?.cached_sample?'The cached Chicago sample is still visible.':'Your plan is safe.');},1500);
  try{
    if(state.currentMode&&!state.currentPosition)throw Error('Set your current position using your location or the map first.');
    const health=await apiFetch('/api/health',{signal:controller.signal});if(!health.ok)throw Error('The server is unavailable. Try again shortly.');
    clearTimeout(waking);$('planner-status').textContent='Server ready. Fetching road times and solving…';
    const response=await apiFetch('/api/optimize?include_exports=false',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(DispatchPlans.payload(state)),signal:controller.signal});
    const data=await response.json();if(!response.ok){renderConstraintIssues(data.issues||[]);throw Error(data.issues?.length?'This plan has conflicting constraints. Review the details below.':DispatchPlans.errorMessage(data));}
    showResult(data);
    const moved=result.snapped_locations.filter(p=>p.distance_meters>200);if(moved.length)toast(`${moved.length} pin${moved.length===1?' was':'s were'} snapped over 200 m to a drivable road.`);
  }catch(error){$('planner-status').className='error';$('planner-status').textContent=DispatchDemo.failure(error)+(result?.cached_sample?' Showing the cached sample, not a live result.':'');toast($('planner-status').textContent);}
  finally{clearTimeout(timeout);clearTimeout(waking);setBusy(false);}
}
$('optimize-btn').onclick=optimize;
let toolsModule;
async function openTools(kind){
 if(!result||(busy&&!result.cached_sample))return;const snapshot=result,button=$(kind==='print'?'print-btn':'export-btn');button.disabled=true;const previous=button.textContent;button.textContent='Preparing…';
 try{if(!toolsModule)toolsModule=await import(document.querySelector('meta[name="tools-script"]').content);await toolsModule.open(kind,{$,node,result:snapshot,apiFetch,current:()=>result,toast});}catch(error){toast(error instanceof TypeError?'Export tools could not load. Reload this page and try again.':error.message);}finally{button.textContent=previous;button.disabled=!result||(busy&&!result.cached_sample);}
}
$('export-btn').onclick=()=>openTools('export');$('print-btn').onclick=()=>openTools('print');
let pendingPlan=null, importGeneration=0, importController;
function downloadText(text,name,type){const url=URL.createObjectURL(new Blob([text],{type}));const link=node('a');link.href=url;link.download=name;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
async function checkedRequest(url,value){const response=await apiFetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});const data=await response.json();if(!response.ok)throw Error(DispatchPlans.errorMessage(data));return data;}
$('save-plan-btn').onclick=async()=>{try{commitVehicleSettings();const data=navigator.onLine?await checkedRequest('/api/plan/validate',DispatchPlans.file(state)):DispatchPlans.file(state);downloadText(JSON.stringify(data,null,2),'dispatch-plan.json','application/json');toast('Plan saved. API key and cached results were excluded.');}catch(error){toast(error.message);}};
$('load-plan-btn').onclick=()=>{if(!busy)$('plan-file').click();};$('import-csv-btn').onclick=()=>{if(!busy)$('csv-file').click();};
async function previewFile(file,kind){
  importController?.abort();importController=new AbortController();const controller=importController;const generation=++importGeneration;
  pendingPlan=null;$('apply-import').disabled=true;$('import-errors').textContent='Validating file…';$('import-preview').replaceChildren();$('import-dialog').showModal();
  try{if(file.size>100000)throw Error('File exceeds 100 KB.');const text=await file.text();let data;
    if(kind==='csv'){const imported=await checkedRequest('/api/import/csv',{csv:text});let stops=imported.stops;if(imported.unresolved?.length){$('import-errors').textContent='Confirm all address matches to continue.';stops=await DispatchImport.review(imported.entries,{container:$('import-preview'),node,signal:controller.signal,search:async(q,signal)=>{const response=await apiFetch('/api/places?'+new URLSearchParams({q}),{signal});const body=await response.json();if(!response.ok)throw Error(DispatchPlans.errorMessage(body));return body;}});}if(generation!==importGeneration)return;data=await checkedRequest('/api/plan/validate',{...DispatchPlans.file(state),plan:{...DispatchPlans.payload(state),stops,completed_stop_ids:[]}});}else{let parsed;try{parsed=JSON.parse(text);}catch{throw Error('Invalid JSON file.');}data=await checkedRequest('/api/plan/validate',parsed);}
    if(generation!==importGeneration||!$('import-dialog').open)return;
    pendingPlan=DispatchPlans.restore(data);$('import-errors').textContent='';$('import-preview').append(node('strong','',`${pendingPlan.stops.length} stops · ${pendingPlan.vehicles.length} vehicle(s)`),...pendingPlan.stops.map(p=>node('p','',`${p.name} · ${p.lat.toFixed(4)}, ${p.lng.toFixed(4)} · demand ${p.demand}`)));$('apply-import').disabled=false;
  }catch(error){if(generation===importGeneration&&$('import-dialog').open)$('import-errors').textContent=error.message;}
}
$('plan-file').onchange=e=>{const file=e.target.files[0];if(file)previewFile(file,'json');e.target.value='';};$('csv-file').onchange=e=>{const file=e.target.files[0];if(file)previewFile(file,'csv');e.target.value='';};
$('import-dialog').addEventListener('close',()=>{importGeneration++;importController?.abort();pendingPlan=null;});$('close-import').onclick=()=>$('import-dialog').close();$('apply-import').onclick=()=>{if(!pendingPlan||busy)return;state=pendingPlan;pendingPlan=null;$('import-dialog').close();setPlacement(false);dirty('Plan loaded. Optimize to fetch current road estimates.');fit();};
$('library-btn').onclick=()=>{if(busy)return;DispatchLibrary.open({node,getState:()=>{commitVehicleSettings();return state;},toast,loadPlan:async(file)=>{if(navigator.onLine){const validated=await checkedRequest('/api/plan/validate',file);state=DispatchPlans.restore(validated);}else{const restored=DispatchPlans.restoreLocal(DispatchPlans.restore(file),sample);if(!restored)throw Error('This saved plan is invalid.');state=restored;}dirty('Saved plan loaded as a new copy. Optimize to refresh road estimates.');fit();},addCustomer:customer=>{if(state.stops.length>=DispatchPlans.MAX_STOPS)throw Error('The plan already has 25 stops.');state.stops.push({...customer,id:crypto.randomUUID()});dirty('Customer added. Optimize to refresh.');fit();}});};
function openDriver(){DispatchDriver.open({node,toast,getState:()=>state,download:downloadText,snapshot:()=>({plan:DispatchPlans.payload(state),result}),reoptimize:async(run,vehicleId)=>{
  state=DispatchPlans.restore({version:1,plan:run.plan});const done=Object.entries(run.statuses).filter(([,s])=>s.status==='delivered').map(([id])=>id);if(done.length===state.stops.length){toast('All deliveries are complete.');return;}
  state.completedStopIds=done;const position=run.positions[vehicleId];state.currentMode=false;state.currentPosition=null;state.fleetContinuation=true;state.vehicles=state.vehicles.map(v=>{const next=v.id===vehicleId?{...v,start_location:position}:{...v};if(run.completedBreaks?.includes(v.id))delete next.driver_break;return next;});
  const now=new Date();state.startTime=`${String(now.getHours()).padStart(2,'0')}:${String(now.getMinutes()).padStart(2,'0')}`;dirty('Reoptimizing remaining deliveries from the last visited stop. Other vehicle starts stay as saved; no GPS tracking is assumed.');fit();await optimize();if(result&&!result.cached_sample){const next=DispatchDriver.create(DispatchPlans.payload(state),result,run.startedAt);next.id=run.id;next.initialPlannedDriveMinutes=run.initialPlannedDriveMinutes;next.statuses=run.statuses;next.positions=run.positions;next.completedBreaks=run.completedBreaks||[];next.deliveryIds=run.deliveryIds||run.plan.stops.map(p=>p.id);DispatchDriver.save(localStorage,next);openDriver();}
}});}
$('driver-btn').onclick=()=>{if(!busy||result?.cached_sample||DispatchDriver.read(localStorage))openDriver();};
function showResult(data){
 $('export-dialog')?.close();$('print-dialog')?.close();result=data;if(routeLayer)map.removeLayer(routeLayer);routeLayer=L.geoJSON(result.geometry,{style:feature=>({color:feature?.properties?.color||'#f36340',weight:5,opacity:.9,lineCap:'round',lineJoin:'round'})}).addTo(map);
 routeLayer.bringToBack();map.invalidateSize({pan:false,animate:false});const bounds=routeLayer.getBounds();if(bounds.isValid())map.fitBounds(bounds.extend(L.latLngBounds(result.matrix.ids.map(pointById).map(p=>[p.lat,p.lng]))),{padding:[55,60],animate:false});renderResult();render();
}
function showRecordedSample(){if(DispatchDemo.isSample(DispatchPlans.payload(state),recorded.plan))showResult(structuredClone(recorded.result));}
render();fit();showRecordedSample();if(!result)$('result-note').textContent='Your saved plan is ready. Fetching current road estimates…';if(navigator.onLine)optimize();else $('planner-status').textContent='Offline. Open Driver mode for a saved run; new road estimates require a connection.';if(new URLSearchParams(location.search).get('driver')==='1')openDriver();
