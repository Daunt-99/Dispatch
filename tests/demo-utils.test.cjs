const test=require('node:test'),assert=require('node:assert/strict');
const {isSample,failure}=require('../app/static/demo-utils.js');
const {plan}=require('../app/data/chicago-sample.json');
test('only the unchanged recorded plan can use the sample',()=>{
 assert(isSample(structuredClone(plan),plan));
 for(const mutate of [p=>p.stops[0].lat+=.01,p=>p.stops.reverse(),p=>p.stops[0].time_window={opens:'09:00',closes:'09:01'},p=>p.vehicles[0].capacity=1,p=>p.stops[0].demand=2,p=>p.service_minutes=4,p=>p.start_time='10:00',p=>p.current_position={...p.depot,id:'current'},p=>p.completed_stop_ids=['s1'],p=>p.return_to_depot=false,p=>p.stops[0].name='Other']){
  const custom=structuredClone(plan);mutate(custom);assert(!isSample(custom,plan));
 }
 const defaults=structuredClone(plan);for(const point of [defaults.depot,...defaults.stops]){delete point.demand;delete point.address;delete point.time_window;}assert(isSample(defaults,plan));
});
test('cold start, offline and server errors remain explicit',()=>{
 assert.match(failure({name:'AbortError'}),/waking up/);assert.match(failure(new TypeError('fetch failed')),/offline/);assert.equal(failure(new Error('No feasible route')),'No feasible route');
});

test('a changed vehicle lock cannot reuse the recorded sample result',()=>{
  const fixture=require('../app/data/chicago-sample.json');const plan=structuredClone(fixture.plan);plan.stops[0].locked_vehicle_id='v1';assert.equal(require('../app/static/demo-utils.js').isSample(plan,fixture.plan),false);
});
