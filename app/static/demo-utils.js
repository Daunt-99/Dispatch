/* Only the exact recorded plan may display the recorded result. */
(function(root){
 'use strict';
 function canonical(plan){
  const point=p=>p?{id:p.id,name:p.name,lat:p.lat,lng:p.lng,address:p.address??'',delivery_notes:p.delivery_notes||'',service_minutes:p.service_minutes??null,demand:p.demand??1,locked_vehicle_id:p.locked_vehicle_id??null,time_window:p.time_window?{opens:p.time_window.opens,closes:p.time_window.closes}:null}:null;
  return JSON.stringify({depot:point(plan.depot),stops:plan.stops.map(point),vehicles:(plan.vehicles||[{id:'v1',name:'Vehicle 1',capacity:null}]).map(v=>({id:v.id,name:v.name,capacity:v.capacity??null,start_location:point(v.start_location),driver_break:v.driver_break||null})),objective:plan.objective||'total_driving',return_to_depot:plan.return_to_depot??true,service_minutes:plan.service_minutes??3,start_time:plan.start_time??'09:00',current_position:point(plan.current_position),completed_stop_ids:plan.completed_stop_ids||[]});
 }
 function isSample(plan,sample){return canonical(plan)===canonical(sample);}
 function failure(error){return error.name==='AbortError'?'The server took too long to respond. It may still be waking up; try again shortly.':error instanceof TypeError?'Cannot reach the server. It may be waking up or your connection may be offline. Try again shortly.':error.message;}
 const api={isSample,failure};if(typeof module==='object'&&module.exports)module.exports=api;else root.DispatchDemo=api;
})(typeof globalThis==='object'?globalThis:this);
