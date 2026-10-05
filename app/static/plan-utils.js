/* Versioned files exclude secrets, cached matrices, and obsolete solved routes. */
(function(root){
  'use strict';
  const vehicles=state=>state.vehicles||[{id:'v1',name:'Vehicle 1',capacity:null}];
  function payload(state){return {depot:state.depot,stops:state.stops,vehicles:vehicles(state),return_to_depot:state.returnToDepot,
    service_minutes:state.serviceMinutes,start_time:state.startTime,current_position:state.currentMode?state.currentPosition:null,
    completed_stop_ids:state.currentMode?state.completedStopIds:[]};}
  function file(state){return {version:1,plan:payload(state)};}
  function restore(data){if(data.version!==1||!data.plan)throw Error('Unsupported plan file version.');const p=data.plan;
    return {depot:p.depot,stops:p.stops,vehicles:p.vehicles,returnToDepot:p.return_to_depot,serviceMinutes:p.service_minutes,
      startTime:p.start_time,currentMode:!!p.current_position,currentPosition:p.current_position,completedStopIds:p.completed_stop_ids};}
  function errorMessage(data){const detail=data.detail;if(typeof detail==='string')return detail;
    if(detail?.rows)return [detail.message,...detail.rows.map(e=>`Row ${e.row} · ${e.field}: ${e.message}`)].join('\n');
    if(Array.isArray(detail))return detail.map(e=>`${e.loc.join('.')}: ${e.msg}`).join('\n');return 'Request failed. Please try again.';}
  const api={payload,file,restore,errorMessage};if(typeof module==='object'&&module.exports)module.exports=api;else root.DispatchPlans=api;
})(typeof globalThis==='object'?globalThis:this);
