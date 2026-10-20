/* Versioned files exclude secrets, cached matrices, and obsolete solved routes. */
(function(root){
  'use strict';
  const MAX_STOPS=25;
  const vehicles=state=>state.vehicles||[{id:'v1',name:'Vehicle 1',capacity:null}];
  function payload(state){return {depot:state.depot,stops:state.stops,vehicles:vehicles(state),return_to_depot:state.returnToDepot,
    service_minutes:state.serviceMinutes,start_time:state.startTime,current_position:state.currentMode?state.currentPosition:null,
    completed_stop_ids:(state.currentMode||state.fleetContinuation)?state.completedStopIds:[],objective:state.objective||'total_driving'};}
  function file(state){return {version:1,plan:payload(state)};}
  function restore(data){if(data.version!==1||!data.plan)throw Error('Unsupported plan file version.');const p=data.plan;
    return {depot:p.depot,stops:p.stops,vehicles:p.vehicles,returnToDepot:p.return_to_depot,serviceMinutes:p.service_minutes,
      startTime:p.start_time,objective:p.objective||'total_driving',fleetContinuation:!p.current_position&&!!p.completed_stop_ids?.length,currentMode:!!p.current_position,currentPosition:p.current_position,completedStopIds:p.completed_stop_ids};}
  function restoreLocal(saved,sample){
    const clock=/^([01]\d|2[0-3]):[0-5]\d$/;
    const validWindow=w=>!w||(clock.test(w.opens)&&clock.test(w.closes)&&w.opens<=w.closes);
    const valid=p=>p&&typeof p.id==='string'&&p.id.length>0&&p.id.length<=80&&typeof p.name==='string'&&p.name.trim()&&p.name.length<=120&&(p.delivery_notes===undefined||(typeof p.delivery_notes==='string'&&p.delivery_notes.length<=1000))&&(p.service_minutes==null||(Number.isInteger(p.service_minutes)&&p.service_minutes>=0&&p.service_minutes<=60))&&validWindow(p.time_window)&&Number.isFinite(p.lat)&&Math.abs(p.lat)<=90&&Number.isFinite(p.lng)&&Math.abs(p.lng)<=180&&(p.demand===undefined||(Number.isInteger(p.demand)&&p.demand>=0&&p.demand<=1000000));
    if(!saved||!valid(saved.depot)||!Array.isArray(saved.stops)||saved.stops.length>MAX_STOPS||!(saved.stops.length>=2||(saved.stops.length===1&&((saved.currentMode&&valid(saved.currentPosition))||saved.vehicles?.some(v=>valid(v.start_location)))))||!saved.stops.every(valid)||new Set([saved.depot.id,...saved.stops.map(p=>p.id)]).size!==saved.stops.length+1||typeof saved.returnToDepot!=='boolean'||!Number.isInteger(saved.serviceMinutes)||saved.serviceMinutes<0||saved.serviceMinutes>60||!clock.test(saved.startTime))return null;
    const state={...sample,...saved};
    state.currentPosition=valid(saved.currentPosition)&&![saved.depot,...saved.stops].some(p=>p.id===saved.currentPosition.id)?saved.currentPosition:null;
    state.vehicles=Array.isArray(saved.vehicles)&&saved.vehicles.length>=1&&saved.vehicles.length<=4&&new Set(saved.vehicles.map(v=>v.id)).size===saved.vehicles.length&&saved.vehicles.every(v=>typeof v.id==='string'&&v.id.length>0&&typeof v.name==='string'&&v.name.trim()&&v.name.length<=80&&(v.capacity===null||(Number.isInteger(v.capacity)&&v.capacity>=0&&v.capacity<=1000000)))?saved.vehicles:structuredClone(sample.vehicles);
    if(!['total_driving','earliest_finish','balanced_workload'].includes(state.objective||'total_driving')||state.vehicles.some(v=>(v.start_location&&(!valid(v.start_location)||v.start_location.time_window))||(v.driver_break&&(!validWindow(v.driver_break)||!Number.isInteger(v.driver_break.duration_minutes)||v.driver_break.duration_minutes<1||v.driver_break.duration_minutes>120))))return null;
    const ids=[state.depot.id,...state.stops.map(p=>p.id),...state.vehicles.map(v=>v.start_location?.id).filter(Boolean),...(saved.currentMode&&state.currentPosition?[state.currentPosition.id]:[])];if(new Set(ids).size!==ids.length)return null;
    const vehicleIds=new Set(state.vehicles.map(v=>v.id));
    if(state.stops.some(p=>p.locked_vehicle_id!=null&&(!vehicleIds.has(p.locked_vehicle_id)))||[state.depot,state.currentPosition,...state.vehicles.map(v=>v.start_location)].some(p=>p?.locked_vehicle_id!=null))return null;
    state.currentMode=!!saved.currentMode;
    state.completedStopIds=Array.isArray(saved.completedStopIds)?[...new Set(saved.completedStopIds)].filter(id=>saved.stops.some(p=>p.id===id)):[];
    return state;
  }
  function resizeFleet(state,count){
    if(!Number.isInteger(count)||count<1||count>4)throw Error('Choose 1–4 vehicles.');
    const next=Array.from({length:count},(_,i)=>vehicles(state)[i]||{id:`v${i+1}`,name:`Vehicle ${i+1}`,capacity:null});
    const blocked=state.stops.filter(p=>p.locked_vehicle_id!=null&&!next.some(v=>v.id===p.locked_vehicle_id));
    if(blocked.length)throw Error(`Unlock or reassign ${blocked.map(p=>p.name).join(', ')} before removing their vehicle.`);
    return next;
  }
  function lockAssignments(stops,result){
    if(!result?.vehicle_routes?.length)throw Error('Optimize first to lock the current assignments.');
    const owners=new Map(result.vehicle_routes.flatMap(r=>r.remaining_stop_ids.map(id=>[id,r.vehicle_id])));
    return stops.map(p=>owners.has(p.id)?{...p,locked_vehicle_id:owners.get(p.id)}:{...p});
  }
  function vehicleDraft(vehicle,fields){
    const name=fields.name.trim(),capacity=fields.capacity===''?null:Number(fields.capacity);
    if(!name||name.length>80||capacity!==null&&(!Number.isInteger(capacity)||capacity<0||capacity>1000000))throw Error('Each vehicle needs a name and a whole-unit capacity (or blank).');
    const draft={...vehicle,name,capacity};delete draft.driver_break;
    if(fields.breakEnabled){const minutes=Number(fields.minutes),clock=/^([01]\d|2[0-3]):[0-5]\d$/;if(!clock.test(fields.opens)||!clock.test(fields.closes)||!Number.isInteger(minutes)||minutes<1||minutes>120)throw Error('Breaks need valid times and 1–120 whole minutes.');const seconds=t=>Number(t.slice(0,2))*3600+Number(t.slice(3))*60;if(seconds(fields.closes)-seconds(fields.opens)<minutes*60)throw Error('The whole break must fit inside its opening/closing window.');draft.driver_break={opens:fields.opens,closes:fields.closes,duration_minutes:minutes};}return draft;
  }
  function errorMessage(data){const detail=data.detail;if(typeof detail==='string')return detail;
    if(detail?.rows)return [detail.message,...detail.rows.map(e=>`Row ${e.row} · ${e.field}: ${e.message}`)].join('\n');
    if(Array.isArray(detail))return detail.map(e=>`${e.loc.join('.')}: ${e.msg}`).join('\n');return 'Request failed. Please try again.';}
  const api={MAX_STOPS,resizeFleet,lockAssignments,payload,file,restore,restoreLocal,vehicleDraft,errorMessage};if(typeof module==='object'&&module.exports)module.exports=api;else root.DispatchPlans=api;
})(typeof globalThis==='object'?globalThis:this);
