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
