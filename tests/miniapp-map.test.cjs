const test=require('node:test');
const assert=require('node:assert/strict');
require('../app/miniapp_static/map-data.js');
const R=require('../app/miniapp_static/map-route.js');
const G=require('../app/miniapp_static/map-geo.js');
const node=k=>R.nodes.get('photo-v1-'+k);
const a=node('f2-stairs-a'),b=node('f2-stairs-b'),room=node('room-205');
const fix=(x,z=0,time=0,accuracy=1.5)=>({lat:55-z/111195,lon:37+x/(111195*Math.cos(55*Math.PI/180)),time,accuracy});
const pair={a:fix(0),b:fix(33)};

test('the six A/B calibration QR and in-app code format resolve to the correct door',()=>{
  for(const floor of [1,2,3])for(const door of ['a','b']) {
    const id='photo-v1-f'+floor+'-stairs-'+door;
    for(const text of ['https://vk.com/app98765_-12345#point='+id,'LISENOK:NAV:1:'+id,'https://vk.ru/write-12345?ref=qr_'+id]){
      const p=R.checkpoint(text,98765,12345);
      assert.equal(p.id,id);assert.equal(p.floor,floor);assert.equal(G.side(p),door);
    }
  }
  for(const text of ['https://vk.com/app999#point='+a.id,'https://vk.com/app98765_-121#point='+a.id,
    'https://other.invalid/app98765_-12345#point='+a.id,'https://vk.com/app98765#point='+a.id+'&point='+b.id,
    'LISENOK:NAV:1:photo-v1-unknown','javascript:alert(1)','__proto__',null]){
    assert.equal(R.checkpoint(text,98765,12345),undefined);
  }
});

test('new QR at the entrance, canteen and stairs В route to all 39 destinations',()=>{
  const starts=[['entry',1],['canteen',1],['f1-hall-stairs',1],['f2-hall-stairs',2]];
  const destinations=R.points.filter(p=>p.room);
  assert.equal(destinations.length,39);
  for(const [suffix,floor] of starts) {
    const src=R.checkpoint('https://vk.com/app98765_-12345#point=photo-v1-'+suffix,98765,12345);
    assert.equal(src,node(suffix));
    assert.equal(src.floor,floor);
    assert.ok(!G.side(src)); // These signs cannot replace an A/B calibration pair.
    for(const end of destinations) {
      const path=R.path(src,end);
      assert.equal(path[0],src);
      assert.equal(path.at(-1),end);
      assert.equal(new Set(path).size,path.length);
      if(src===end)assert.deepEqual(R.steps(path),[]);
      else assert.equal(R.steps(path).at(-1).b,end);
      const inHalls=['Спортзал','Актовый зал'].includes(end.room);
      const walkable=floor===1 ? end.floor===1 : inHalls;
      assert.equal(R.path(src,end,true).length>0,walkable);
      if(floor===2 && !inHalls)assert.equal(path[1],node('f1-hall-stairs'));
    }
  }
});

test('all 234 routes from the six A/B stair QR, vertical cuts and no-stairs constraint',()=>{
  const ends=R.points.filter(p=>p.room),sources=R.points.filter(G.side);
  assert.equal(ends.length,39);assert.equal(sources.length,6);
  for(const src of sources)for(const end of ends) {
    const route=R.path(src,end);
    assert.equal(route[0],src);assert.equal(route.at(-1),end);
    assert.equal(R.steps(route).at(-1).b,end);
    assert.equal(new Set(route).size,route.length);
    assert.ok(R.steps(route).every(s=>s.line && !s.line.includes('undefined')));
    const upstairsHall=['Спортзал','Актовый зал'].includes(end.room);
    assert.equal(R.path(src,end,true).length>0,src.floor===end.floor && !upstairsHall);
    if(upstairsHall) {
      assert.ok(route.includes(node('f1-connector')));
      assert.ok(route.includes(node('f2-hall-stairs')));
    }
  }
  assert.equal(R.steps(R.path(a,room))[0].symbol,'←');
  assert.equal(R.steps(R.path(b,room))[0].symbol,'→');
  assert.equal(R.steps(R.path(a,node('room-301')))[0].vertical,true);
  assert.equal(R.steps(R.path(node('f1-stairs-a'),node('room-301')))[0].b.floor,3);
  assert.equal(R.steps(R.path(a,node('room-206')))[1].symbol,'→');
  assert.equal(R.steps(R.path(a,room))[1].symbol,'←');
  assert.deepEqual(R.path(a,null),[]);
  assert.deepEqual(R.steps([a]),[]);
});

test('the first floor leads to the canteen and rooms, only the gym needs the next floor',()=>{
  const start=node('entry'),landing=node('f1-hall-stairs'),gym=node('gym');
  for(const key of ['canteen','room-111','room-112','room-113','room-114','room-115','room-116']){
    const target=node(key),path=R.path(start,target,true),steps=R.steps(path);
    assert.ok(path.includes(landing) && path.every(p=>p.floor===1));
    assert.ok(steps.every(s=>!s.vertical));
    assert.equal(R.steps(R.path(target,start))[0].symbol,'↑');
    assert.equal(steps.at(-1).symbol,key==='canteen'||Number(target.room)%2?'→':'←');
    if(key!=='canteen')assert.equal(steps.at(-2).symbol,'←');
  }
  assert.equal(gym.floor,2);
  assert.deepEqual(R.path(start,gym,true),[]);
  assert.ok(R.steps(R.path(start,gym)).some(s=>s.a===landing && s.vertical && s.b.floor===2));
  for(const [a,b] of globalThis.LisenokPlan.edges){
    const p=R.nodes.get(a),q=R.nodes.get(b);
    assert.ok(p.x===q.x || p.z===q.z,'avoid diagonal through a wall: '+a+' / '+b);
  }
});

test('registration maps position relative to two doors, even if the corridor runs north',()=>{
  const ref=G.reference(pair);
  assert.ok(Math.abs(ref.scale-3)<.001);
  assert.ok(R.dist(ref.project(fix(33),2),b)<.00001);
  const turned=G.reference({a:fix(0),b:fix(0,-33)});
  const mid=turned.project(fix(3,-16.5),3);
  assert.ok(Math.abs(mid.x)<.001 && Math.abs(mid.z-1)<.001);
  assert.equal(mid.floor,3);
  for(const p of [null,{}, {a:pair.a,b:fix(2)}, {a:pair.a,b:fix(1300)},
    {a:pair.a,b:fix(30,0,0,28)}, {a:pair.a,b:fix(NaN)}, {a:pair.a,b:fix(33,0,0,0)}]){
    assert.equal(G.reference(p),null);
  }
});

test('sustained deviation warns, noisy fixes freeze, two readings clear the alert',()=>{
  const ref=G.reference(pair),tracker=G.tracker(ref,a),path=R.path(a,room);
  const at=(x,z,t,accuracy)=>tracker.sample(fix(x,z,t,accuracy),path,t);
  assert.equal(at(21,0,2000).status,'mismatch');
  assert.equal(at(0,0,3000).status,'tracking');
  assert.equal(at(0,0,3000).status,'old');
  assert.equal(at(3,0,4000).aligned,true);
  assert.equal(at(5,7,6000).status,'tracking');
  assert.equal(at(5,9,7000,48).status,'weak');
  assert.equal(at(5,9,8000).status,'tracking');
  assert.equal(at(5,9,10000).status,'tracking');
  assert.equal(at(5,9,12000).status,'away');
  assert.equal(at(5,1,14500).status,'away');
  assert.equal(at(6,1,15500).status,'tracking');
  assert.equal(at(40,0,16000).status,'weak');
  assert.equal(tracker.sample(fix(4,0,25000),path,38000).status,'weak');
});

test('project only onto current floor until QR confirms a staircase exit',()=>{
  const path=R.path(a,node('room-305'));
  const close=R.nearest({x:2.7,z:0,floor:2},path);
  assert.equal(close.pos,a);assert.equal(close.index,0);assert.ok(close.error>7);
  assert.equal(R.nearest({x:1,z:0,floor:1},path),null);
});
