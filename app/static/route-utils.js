/* Pure order/cost helpers shared by the UI and dependency-free Node tests. */
(function(root){
  'use strict';
  function reorder(stops, fromId, toId){
    const from=stops.findIndex(p=>p.id===fromId),to=stops.findIndex(p=>p.id===toId);
    if(from<0||to<0||from===to)return stops.slice();
    const next=stops.slice(),[moved]=next.splice(from,1);next.splice(to,0,moved);return next;
  }
  function compare(state,result){
    if(result.vehicle_routes?.length>=1&&result.vehicle_routes.some(r=>r.breaks?.length)){return {drive_seconds:result.baseline_seconds,total_seconds:result.total_seconds,waiting_seconds:result.waiting_seconds,feasible:result.baseline_feasible,saved_seconds:result.saved_seconds,saved_percent:result.saved_percent};}
    if(result.vehicle_routes?.length>1){
      const parts=result.vehicle_routes.map(r=>compare(state,{...r,matrix:r.matrix||result.matrix}));const drive=parts.reduce((s,p)=>s+p.drive_seconds,0),feasible=parts.every(p=>p.feasible);
      return {drive_seconds:drive,total_seconds:Math.max(...parts.map(p=>p.total_seconds)),waiting_seconds:parts.reduce((s,p)=>s+p.waiting_seconds,0),feasible,saved_seconds:feasible?drive-result.drive_seconds:null,saved_percent:feasible?(drive?100*(drive-result.drive_seconds)/drive:0):null};
    }
    if(result.remaining_stop_ids.length===0)return {drive_seconds:0,total_seconds:0,waiting_seconds:0,feasible:true,saved_seconds:0,saved_percent:0};
    const remaining=state.stops.filter(p=>result.remaining_stop_ids.includes(p.id));
    const order=[result.order[0],...remaining.map(p=>p.id),...(state.returnToDepot?[state.depot.id]:[])];
    if(!result.matrix?.ids||!result.matrix?.durations)throw Error('Road matrix is unavailable. Optimize again.');
    const index=new Map(result.matrix.ids.map((id,i)=>[id,i]));
    const seconds=time=>{const [h,m]=time.split(':').map(Number);return h*3600+m*60;};
    let drive=0,elapsed=0,waiting=0,feasible=true;
    for(let i=1;i<order.length;i++){
      const a=index.get(order[i-1]),b=index.get(order[i]);
      if(a===undefined||b===undefined)throw Error('Road matrix does not match the delivery order. Optimize again.');
      const road=result.matrix.durations[a][b];
      if(!Number.isFinite(road)||road<0)throw Error('Road cost is unavailable. Optimize again.');
      drive+=road;elapsed+=Math.round(road*1000)/1000;
      const stop=remaining.find(p=>p.id===order[i]);
      if(stop){
        if(stop.time_window){
          const opens=seconds(stop.time_window.opens)-seconds(state.startTime),closes=seconds(stop.time_window.closes)-seconds(state.startTime);
          const wait=Math.max(0,opens-elapsed);elapsed+=wait;waiting+=wait;feasible=feasible&&elapsed<=closes;
        }
        elapsed+=(stop.service_minutes??state.serviceMinutes)*60;
      }
    }
    return {drive_seconds:drive,total_seconds:elapsed,waiting_seconds:waiting,feasible,
      saved_seconds:feasible?drive-result.drive_seconds:null,
      saved_percent:feasible?(drive?100*(drive-result.drive_seconds)/drive:0):null};
  }
  const api={reorder,compare};
  if(typeof module==='object'&&module.exports)module.exports=api;else root.DispatchRoutes=api;
})(typeof globalThis==='object'?globalThis:this);
