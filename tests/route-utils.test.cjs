const {test}=require('node:test');
const assert=require('node:assert/strict');
const {reorder,compare}=require('../app/static/route-utils.js');
const stops=[{id:'a'},{id:'b'},{id:'z'}];
test('drag move preserves IDs and input, arrows use same helper',()=>{
  assert.deepEqual(reorder(stops,'a','z').map(p=>p.id),['b','z','a']);
  assert.deepEqual(stops.map(p=>p.id),['a','b','z']);
  assert.deepEqual(reorder(stops,'z','a').map(p=>p.id),['z','a','b']);
  assert.deepEqual(reorder(stops,'missing','a'),stops);
});
const state={depot:{id:'d'},stops:stops.slice(0,2),returnToDepot:true,serviceMinutes:3,startTime:'09:00'};
const result={order:['d','a','b','d'],remaining_stop_ids:['a','b'],drive_seconds:360,
  matrix:{ids:['d','a','b'],durations:[[0,120,600],[600,0,120],[120,600,0]]}};
test('instant reordered comparison uses directed OSRM matrix and preserves optimized route',()=>{
  const reordered={...state,stops:reorder(state.stops,'a','b')};
  const cost=compare(reordered,result);
  assert.equal(cost.drive_seconds,1800);assert.equal(cost.saved_seconds,1440);
  assert.equal(cost.saved_percent,80);assert.equal(cost.total_seconds,2160);
  assert.deepEqual(result.order,['d','a','b','d']);
});
test('infeasible entered order has no savings; waiting included',()=>{
  const windowed={...state,stops:[{id:'b',time_window:{opens:'09:00',closes:'09:10'}},{id:'a',time_window:{opens:'09:10',closes:'09:10'}}]};
  const cost=compare(windowed,result);assert.equal(cost.feasible,false);assert.equal(cost.saved_seconds,null);assert.equal(cost.saved_percent,null);
  const waiting=compare({...state,stops:[{id:'a',time_window:{opens:'09:10',closes:'09:10'}},{id:'b'}]},result);
  assert.equal(waiting.waiting_seconds,480);assert.equal(waiting.total_seconds,1200);assert.equal(waiting.feasible,true);
});
test('current-position comparison excludes completed and returns to original depot',()=>{
  const current={...result,order:['c','b','d'],remaining_stop_ids:['b'],drive_seconds:720,matrix:{ids:['c','b','d'],durations:[[0,120,600],[600,0,600],[120,600,0]]}};
  assert.equal(compare(state,current).drive_seconds,720);
  assert.equal(compare({...state,returnToDepot:false},current).drive_seconds,120);
});
test('missing road costs produce errors instead of approximate distances',()=>{
  const missing={...result,matrix:{ids:['d'],durations:[[0]]}};
  assert.throws(()=>compare(state,missing),/does not match/);
  assert.throws(()=>compare(state,{...result,matrix:{...result.matrix,durations:[[0,null,600],[600,0,120],[120,600,0]]}}),/unavailable/);
});
test('a reordered feasible baseline can beat an unproven solution; savings are signed',()=>{
  const unproven={...result,drive_seconds:400};
  assert.equal(compare(state,unproven).saved_seconds,-40);
  assert.ok(compare(state,unproven).saved_percent<0);
});
const Plans=require('../app/static/plan-utils.js');
test('plan save/load includes full active plan and excludes keys and results',()=>{
  const active={...state,vehicles:[{id:'v1',name:'A',capacity:5}],currentMode:true,currentPosition:{id:'c',name:'Current',lat:41,lng:-87},completedStopIds:['a'],apiKey:'secret',result:{stale:true}};
  const file=Plans.file(active);assert.equal(file.version,1);assert.equal(file.plan.vehicles[0].capacity,5);
  assert.deepEqual(file.plan.completed_stop_ids,['a']);assert.equal(file.plan.current_position.id,'c');
  assert.ok(!JSON.stringify(file).includes('secret'));assert.ok(!JSON.stringify(file).includes('stale'));
  assert.deepEqual(Plans.restore(file).vehicles,active.vehicles);assert.throws(()=>Plans.restore({version:2}),/Unsupported/);
});
test('row errors remain readable and structured validation is explicit',()=>{
  assert.match(Plans.errorMessage({detail:{message:'Rejected',rows:[{row:3,field:'lat',message:'Invalid'}]}}),/Row 3 · lat: Invalid/);
  assert.match(Plans.errorMessage({detail:[{loc:['body','plan'],msg:'Required'}]}),/body.plan: Required/);
});
test('fleet comparison holds assigned split fixed and sums directed costs',()=>{
  const fleet={...result,drive_seconds:1440,vehicle_routes:[{...result,order:['d','a','d'],remaining_stop_ids:['a'],drive_seconds:720},{...result,order:['d','b','d'],remaining_stop_ids:['b'],drive_seconds:720}]};
  assert.equal(compare(state,fleet).drive_seconds,1440);assert.equal(compare(state,fleet).saved_seconds,0);
  const idle={...result,order:['d'],remaining_stop_ids:[],drive_seconds:0};assert.equal(compare(state,idle).drive_seconds,0);
});

test('local restoration keeps imported custom service, fleet capacities, and a single-stop continuation',()=>{
  const sample={vehicles:[{id:'v1',name:'Vehicle 1',capacity:null}]};
  const saved={depot:{id:'d',name:'Depot',lat:41,lng:-87},stops:[{id:'a',name:'A',lat:42,lng:-88,demand:0}],vehicles:[{id:'v1',name:'Van',capacity:0}],currentMode:true,currentPosition:{id:'c',name:'Current',lat:41.1,lng:-87.1},completedStopIds:[],returnToDepot:false,startTime:'09:00',serviceMinutes:7};
  const restored=Plans.restoreLocal(saved,sample);
  assert.equal(restored.serviceMinutes,7);assert.equal(restored.stops.length,1);assert.equal(restored.vehicles[0].capacity,0);assert.equal(restored.currentPosition.id,'c');
  assert.equal(Plans.restoreLocal({...saved,currentMode:false},sample),null);
  assert.equal(Plans.restoreLocal({...saved,serviceMinutes:61},sample),null);
  assert.equal(Plans.restoreLocal({...saved,stops:[{...saved.stops[0],lat:NaN}]},sample),null);
});

test('25-stop plans restore locally and survive JSON, but 26 are rejected',()=>{
  const p={depot:{id:'d',name:'Depot',lat:41,lng:-87},stops:Array.from({length:25},(_,i)=>({id:'s'+i,name:'Stop '+i,lat:41,lng:-87})),vehicles:[{id:'v1',name:'Van',capacity:null}],returnToDepot:true,serviceMinutes:3,startTime:'09:00',completedStopIds:[]};
  assert.equal(Plans.MAX_STOPS,25);assert.equal(Plans.restoreLocal(p,p).stops.length,25);
  assert.equal(Plans.restore(Plans.file(p)).stops.length,25);
  assert.equal(Plans.restoreLocal({...p,stops:[...p.stops,{id:'extra',name:'Extra',lat:41,lng:-87}]},p),null);
});

test('vehicle locks survive files and local reload; removing a referenced vehicle is explicit',()=>{
  const p={depot:{id:'d',name:'Depot',lat:41,lng:-87},stops:[{id:'a',name:'A',lat:41,lng:-87,locked_vehicle_id:'blue'},{id:'b',name:'B',lat:41,lng:-87}],vehicles:[{id:'red',name:'Red',capacity:null},{id:'blue',name:'Blue',capacity:null}],returnToDepot:true,serviceMinutes:3,startTime:'09:00',completedStopIds:[]};
  assert.equal(Plans.restore(Plans.file(p)).stops[0].locked_vehicle_id,'blue');
  assert.equal(Plans.restoreLocal(p,p).stops[0].locked_vehicle_id,'blue');
  assert.throws(()=>Plans.resizeFleet(p,1),/Unlock or reassign A/);
  assert.equal(Plans.resizeFleet(p,3).length,3);
  assert.equal(Plans.restoreLocal({...p,stops:[{...p.stops[0],locked_vehicle_id:'missing'},p.stops[1]]},p),null);
  const locked=Plans.lockAssignments(p.stops,{vehicle_routes:[{vehicle_id:'red',remaining_stop_ids:['a']},{vehicle_id:'blue',remaining_stop_ids:['b']}]});
  assert.deepEqual(locked.map(s=>s.locked_vehicle_id),['red','blue']);assert.equal(p.stops[0].locked_vehicle_id,'blue');
  assert.throws(()=>Plans.lockAssignments(p.stops,null),/Optimize first/);
});

test('lean fleet results compare against the shared matrix without duplicate per-vehicle payloads',()=>{
  const fleet={...result,drive_seconds:1440,vehicle_routes:[{order:['d','a','d'],remaining_stop_ids:['a'],drive_seconds:720},{order:['d','b','d'],remaining_stop_ids:['b'],drive_seconds:720}]};
  assert.equal(compare(state,fleet).drive_seconds,1440);assert.equal(compare(state,fleet).saved_seconds,0);
  assert.throws(()=>compare(state,{...result,matrix:undefined}),/Road matrix is unavailable/);
});
