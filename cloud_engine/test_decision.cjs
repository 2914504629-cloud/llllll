'use strict';
const assert=require('node:assert/strict');
const {applyQuote,confirmedMarkets,marketValues,grade,scoreRule,decide,evaluate}=require('./decision.cjs');
const now=Date.parse('2026-12-27T15:00:00+08:00');
const base={code:'周日006',sport:'FTB',home:'水晶宫',away:'阿森纳',homeKey:'CRY',awayKey:'ARS',
  saleYmd:'2026-12-27',matchYmd:'2026-12-28',time:'12-28 03:00',quoteSource:'500彩票网',
  verifiedBy:'彩票宝',verifiedPools:['HAD','HHAD'],spH:7,spD:4.65,spA:1.28,spHhad:[2.92,3.55,1.94],rqLine:1,
  fetchedAt:new Date(now).toISOString(),expiresAt:new Date(now+3600000).toISOString(),
  saleEnd:'2026-12-27T23:00:00+08:00'};
const bk={...base,sport:'BKT',code:'周日316',homeKey:'ORL',awayKey:'MIL',home:'魔术',away:'雄鹿',
  spHome:1.75,spAway:2.11,spHdcLine:-7.5,spHdcHome:1.7,spHdcAway:1.7,spTotLine:220.5,spOver:1.7,spUnder:1.7,
  verifiedPools:['MNL','HDC','HILO']};
const ref={home:1.31,away:3.55,line:-7.5,total:220.5};
const input=x=>({verified:x.verifiedPools,home:{},away:{},ref});
const m={homeName:base.home,awayName:base.away,alphaA:1.78,steam30m:.022,sharpHad:[5.4,3.95,1.62]};
applyQuote(m,base,input(base));
assert.deepEqual(m.sharpHad,[7,4.65,1.28]);
assert.equal(m.steam30m,0);
assert.equal(m.alphaA,1);
function candidate(code,ev=.09){return {code,ev,gate:.045,rawProb:.6,passes:false,quoted:true}}
function testDirection(f,code,score,prob,ok,other){
  const c=candidate(code);
  const candidates=other?[c,other]:[c];
  confirmedMarkets.set(f,{engine:true,now,snapshot:marketValues(f)});
  const why=decide(f,candidates,score,prob);
  assert.equal(c.passes,ok,code+' '+score+' '+why);
  assert.equal(Boolean(why),!ok);
  if(other)assert.equal(other.passes,false);
}
testDirection(m,'HAD_H',[1,2],[.15,.21,.64],false,candidate('HAD_A',.08));
testDirection(m,'HAD_A',[1,2],[.15,.21,.64],true);
testDirection(m,'HAD_H',[1,2],[.6,.2,.2],false);
testDirection(m,'HHAD_D',[1,2],[.15,.21,.64],true);
testDirection(m,'HHAD_A',[1,2],[.15,.21,.64],false);
applyQuote(m,{...base,spHhad:undefined,rqLine:undefined},input(base));
assert.deepEqual(m.spHhad,[0,0,0]);
assert.equal(m.rqLine,0);
const b={spMlHome:4,sharpHdcLine:11.5,wnmSpAway:[7,8,9]};
applyQuote(b,bk,input(bk));
assert.equal(b.sharpHdcLine,-7.5);
assert.deepEqual(b.wnmSpAway,[0,0,0,0,0,0]);
for(const [code,ok] of [['MNL_H',true],['MNL_A',false],['HDC_H',false],['HDC_A',true],['HILO_O',false],['HILO_U',true]])
  testDirection(b,code,[106,111],[.7,.3],ok);
testDirection(b,'MNL_H',[110,110],[.7,.3],false);
assert.equal(grade(scoreRule('WNM_H1_5',b),106,111),true);
assert.equal(grade(scoreRule('WNM_H6_10',b),106,111),false);
assert.equal(grade(scoreRule('HILO_U',{spTotLine:217}),106,111),null);
applyQuote(b,{...bk,spHome:undefined,spHdcHome:undefined,spUnder:0},input(bk));
assert.deepEqual([b.spMlAway,b.spMlHome,b.spHdcAway,b.spHdcLine,b.spOver,b.spTotLine],[0,0,0,0,0,0]);
const g={...bk,eventId:'NBA_test',phase:'pre',spHome:ref.home,spAway:ref.away,sharpHdcLine:ref.line,sharpTotLine:ref.total};
const go=(x={},games=[g])=>evaluate({...bk,...x},games,[{...bk,state:'priced'}],{},now);
const approved=go();
assert.equal(approved.pick,'MNL_H');
assert.equal(grade(approved.rule,...approved.score),true);
for(const change of [{closed:true},{conflict:true},{disputedExtras:['WNM']},{fixtureMismatch:true},
    {spHome:null},{spOver:0},{verifiedBy:null},{unconfirmedByPrimary:true},{verifiedPools:['MNL']},
    {expiresAt:new Date(now).toISOString()},{saleEnd:new Date(now).toISOString()}])
  assert.equal(go(change).pick,'');
for(const games of [[],[g,g],[{...g,phase:'in'}],[{...g,homeKey:'HOU'}],[{...g,time:'12-28 04:30'}],[{...g,sharpTotLine:0}]])
  assert.equal(go({},games).pick,'');
const actual=evaluate(base,[{...base,phase:'pre',eventId:'FTB_test'}],[{...base,state:'priced'}],{},now);
assert.equal(actual.pick,'');
assert.match(actual.reason,/历史数据不足/);
console.log('Decision guard cases passed');
