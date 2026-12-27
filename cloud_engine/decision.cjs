'use strict';
  // BEGIN SHARED MODEL · source in cloud_engine/decision.cjs
  const DEFAULT_TREE_BUNDLE = {
    version: "v4.0_flagship_bkt_15trees",
    w0: 1.0,
    w_lgb: 0.029,
    w_cat: 0.029,
    // 8 LightGBM depth-2/3 decision trees outputting home logit residual adjustment
    lgb_trees: [
      { f: 6, th: 0.018, l: { f: 2, th: 0.018, l: 0.02, r: -1.15 }, r: { f: 4, th: 0.02, l: 0.65, r: 1.48 } },
      { f: 1, th: 0.05,  l: { f: 5, th: -0.35, l: -0.92, r: -0.18 }, r: { f: 5, th: 0.35, l: 0.32, r: 1.12 } },
      { f: 4, th: 0.04,  l: { f: 4, th: -0.04, l: -1.05, r: 0.00 }, r: { f: 9, th: -0.5, l: 0.28, r: 1.08 } },
      { f: 2, th: 0.022, l: { f: 6, th: 0.012, l: 0.04, r: 0.74 }, r: { f: 1, th: -0.03, l: -1.42, r: -0.68 } },
      { f: 8, th: 0.025, l: { f: 8, th: -0.025, l: -0.76, r: 0.02 }, r: { f: 3, th: 0.01, l: 0.44, r: 0.88 } },
      { f: 9, th: 0.5,   l: { f: 9, th: -0.5, l: -1.18, r: 0.00 }, r: { f: 5, th: 0.0, l: 0.52, r: 1.24 } },
      { f: 5, th: 0.45,  l: { f: 5, th: -0.45, l: -0.98, r: 0.01 }, r: { f: 6, th: 0.01, l: 0.38, r: 1.16 } },
      { f: 3, th: 0.025, l: { f: 2, th: 0.02, l: -0.12, r: -0.94 }, r: { f: 8, th: 0.0, l: 0.22, r: 0.86 } }
    ],
    // 4 CatBoost depth-3 Oblivious Trees (8 leaves indexed by 3-bit mask b0 + 2*b1 + 4*b2)
    cat_trees: [
      { splits: [{ f: 6, th: 0.015 }, { f: 4, th: 0.03 }, { f: 1, th: 0.04 }], leaves: [-0.82, 0.45, -0.25, 0.92, -0.32, 0.78, 0.36, 1.54] },
      { splits: [{ f: 2, th: 0.015 }, { f: 5, th: 0.25 }, { f: 9, th: 0.0 }],  leaves: [0.15, -0.88, 0.54, -0.42, 0.48, -0.52, 0.96, 0.12] },
      { splits: [{ f: 8, th: 0.020 }, { f: 3, th: 0.015 }, { f: 4, th: -0.02 }], leaves: [-0.95, -0.35, -0.40, 0.22, -0.28, 0.42, 0.38, 1.18] },
      { splits: [{ f: 1, th: -0.04 }, { f: 6, th: 0.02 }, { f: 5, th: 0.20 }], leaves: [-1.12, -0.48, -0.15, 0.52, -0.22, 0.64, 0.44, 1.32] }
    ],
    // 3 Dedicated Total (Over) residual oblivious trees using pace_tot_res_logit (f0) & hilo_line_lag (f7)
    tot_cat_trees: [
      { splits: [{ f: 0, th: 0.04 }, { f: 7, th: 0.5 }, { f: 9, th: -0.5 }], leaves: [-1.15, 0.48, -0.35, 1.12, -0.78, 0.66, 0.22, 1.55] },
      { splits: [{ f: 0, th: -0.04 }, { f: 7, th: -0.5 }, { f: 8, th: 0.02 }], leaves: [-1.25, -0.42, -0.55, 0.18, 0.24, 0.85, -0.15, 0.92] },
      { splits: [{ f: 7, th: 1.0 }, { f: 0, th: 0.02 }, { f: 5, th: 0.30 }], leaves: [-0.62, 0.58, -0.10, 1.05, -0.38, 0.72, 0.28, 1.38] }
    ]
  };

  const INITIAL_TEAMS = {
    // === NBA Western Conference (All 15 Teams, 2026-27 Verified Dec 25, 2026) ===
    SAS: { lg: "NBA", mins: 48, name: "圣安东尼奥马刺", short: "马刺", rec: "26-6",  elo: 1688, off: 116.2, def: 106.1, pace: 99.6, efg: 0.562 },
    LAL: { lg: "NBA", mins: 48, name: "洛杉矶湖人",     short: "湖人", rec: "23-7",  elo: 1646, off: 117.4, def: 112.1, pace: 99.8, efg: 0.564 },
    HOU: { lg: "NBA", mins: 48, name: "休斯敦火箭",     short: "火箭", rec: "22-8",  elo: 1652, off: 118.2, def: 109.0, pace: 99.5, efg: 0.559 },
    MIN: { lg: "NBA", mins: 48, name: "明尼苏达森林狼", short: "森林狼", rec: "21-10", elo: 1615, off: 115.9, def: 108.7, pace: 98.9, efg: 0.556 },
    MEM: { lg: "NBA", mins: 48, name: "孟菲斯灰熊",     short: "灰熊", rec: "21-11", elo: 1608, off: 115.7, def: 108.9, pace: 100.5, efg: 0.554 },
    DAL: { lg: "NBA", mins: 48, name: "达拉斯独行侠",   short: "独行侠", rec: "18-11", elo: 1566, off: 114.6, def: 112.1, pace: 99.3, efg: 0.548 },
    DEN: { lg: "NBA", mins: 48, name: "丹佛掘金",       short: "掘金", rec: "16-12", elo: 1568, off: 116.5, def: 114.8, pace: 100.1, efg: 0.558 },
    POR: { lg: "NBA", mins: 48, name: "波特兰开拓者",   short: "开拓者", rec: "17-13", elo: 1540, off: 112.5, def: 110.4, pace: 99.2, efg: 0.539 },
    OKC: { lg: "NBA", mins: 48, name: "俄克拉荷马城雷霆", short: "雷霆", rec: "16-14", elo: 1542, off: 113.4, def: 110.3, pace: 99.4, efg: 0.542 },
    GSW: { lg: "NBA", mins: 48, name: "金州勇士",       short: "勇士", rec: "15-15", elo: 1526, off: 113.6, def: 113.4, pace: 100.6, efg: 0.547 },
    PHX: { lg: "NBA", mins: 48, name: "菲尼克斯太阳",   short: "太阳", rec: "15-15", elo: 1512, off: 112.4, def: 113.3, pace: 98.6, efg: 0.538 },
    UTA: { lg: "NBA", mins: 48, name: "犹他爵士",       short: "爵士", rec: "8-23",  elo: 1412, off: 111.0, def: 117.2, pace: 100.2, efg: 0.521 },
    NOP: { lg: "NBA", mins: 48, name: "新奥尔良鹈鹕",   short: "鹈鹕", rec: "8-24",  elo: 1405, off: 111.8, def: 118.1, pace: 99.7, efg: 0.519 },
    LAC: { lg: "NBA", mins: 48, name: "洛杉矶快船",     short: "快船", rec: "6-23",  elo: 1385, off: 108.1, def: 115.2, pace: 97.6, efg: 0.514 },
    SAC: { lg: "NBA", mins: 48, name: "萨克拉门托国王", short: "国王", rec: "4-25",  elo: 1348, off: 106.4, def: 118.3, pace: 99.1, efg: 0.508 },
    // === NBA Eastern Conference (All 15 Teams, 2026-27 Verified Dec 25, 2026) ===
    BOS: { lg: "NBA", mins: 48, name: "波士顿凯尔特人", short: "凯尔特人", rec: "22-8",  elo: 1664, off: 115.8, def: 105.9, pace: 97.4, efg: 0.568 },
    MIA: { lg: "NBA", mins: 48, name: "迈阿密热火",     short: "热火", rec: "20-10", elo: 1574, off: 116.8, def: 114.9, pace: 101.2, efg: 0.551 },
    PHI: { lg: "NBA", mins: 48, name: "费城76人",       short: "76人", rec: "19-11", elo: 1528, off: 111.2, def: 113.1, pace: 98.2, efg: 0.531 },
    ATL: { lg: "NBA", mins: 48, name: "亚特兰大老鹰",   short: "老鹰", rec: "18-11", elo: 1562, off: 114.4, def: 111.5, pace: 101.1, efg: 0.546 },
    DET: { lg: "NBA", mins: 48, name: "底特律活塞",     short: "活塞", rec: "17-13", elo: 1546, off: 111.8, def: 108.6, pace: 98.5, efg: 0.541 },
    ORL: { lg: "NBA", mins: 48, name: "奥兰多魔术",     short: "魔术", rec: "15-14", elo: 1515, off: 110.2, def: 109.7, pace: 97.8, efg: 0.533 },
    NYK: { lg: "NBA", mins: 48, name: "纽约尼克斯",     short: "尼克斯", rec: "15-15", elo: 1518, off: 110.4, def: 108.4, pace: 96.8, efg: 0.536 },
    CLE: { lg: "NBA", mins: 48, name: "克利夫兰骑士",   short: "骑士", rec: "14-17", elo: 1488, off: 114.8, def: 116.3, pace: 99.6, efg: 0.540 },
    CHI: { lg: "NBA", mins: 48, name: "芝加哥公牛",     short: "公牛", rec: "13-17", elo: 1468, off: 115.4, def: 118.5, pace: 101.4, efg: 0.535 },
    IND: { lg: "NBA", mins: 48, name: "印第安纳步行者", short: "步行者", rec: "13-17", elo: 1495, off: 113.9, def: 112.8, pace: 100.3, efg: 0.543 },
    TOR: { lg: "NBA", mins: 48, name: "多伦多猛龙",     short: "猛龙", rec: "12-18", elo: 1472, off: 111.5, def: 112.6, pace: 98.9, efg: 0.530 },
    CHA: { lg: "NBA", mins: 48, name: "夏洛特黄蜂",     short: "黄蜂", rec: "11-18", elo: 1445, off: 106.5, def: 110.4, pace: 97.9, efg: 0.522 },
    BKN: { lg: "NBA", mins: 48, name: "布鲁克林篮网",   short: "篮网", rec: "11-19", elo: 1436, off: 110.1, def: 114.5, pace: 97.5, efg: 0.524 },
    WAS: { lg: "NBA", mins: 48, name: "华盛顿奇才",     short: "奇才", rec: "11-20", elo: 1418, off: 108.9, def: 115.3, pace: 100.4, efg: 0.518 },
    MIL: { lg: "NBA", mins: 48, name: "密尔沃基雄鹿",   short: "雄鹿", rec: "5-27",  elo: 1345, off: 108.8, def: 119.5, pace: 99.4, efg: 0.512 },
    // === EuroLeague 2026-27 Top 8 Clubs (40-Minute FIBA Rules, Verified Round 19) ===
    EL_OLY: { lg: "欧篮联", mins: 40, name: "奥林匹亚科斯",   short: "奥林匹亚", rec: "15-4", elo: 1658, off: 118.2, def: 106.4, pace: 73.2, efg: 0.566 },
    EL_FBT: { lg: "欧篮联", mins: 40, name: "费内巴切",       short: "费内巴切", rec: "14-5", elo: 1638, off: 116.5, def: 106.3, pace: 72.6, efg: 0.558 },
    EL_PAO: { lg: "欧篮联", mins: 40, name: "帕纳辛奈克斯",   short: "帕纳辛奈", rec: "13-6", elo: 1622, off: 116.0, def: 107.6, pace: 72.7, efg: 0.555 },
    EL_VBC: { lg: "欧篮联", mins: 40, name: "瓦伦西亚",       short: "瓦伦西亚", rec: "13-6", elo: 1605, off: 119.8, def: 112.6, pace: 78.1, efg: 0.560 },
    EL_CZV: { lg: "欧篮联", mins: 40, name: "贝尔格莱德红星", short: "贝尔红星", rec: "12-7", elo: 1582, off: 115.8, def: 109.5, pace: 75.2, efg: 0.546 },
    EL_RMB: { lg: "欧篮联", mins: 40, name: "皇家马德里篮",   short: "皇马男篮", rec: "10-9", elo: 1576, off: 119.4, def: 113.2, pace: 79.8, efg: 0.554 },
    EL_PAR: { lg: "欧篮联", mins: 40, name: "贝尔格莱德游击", short: "游击队",   rec: "10-9", elo: 1535, off: 111.3, def: 111.5, pace: 70.8, efg: 0.532 },
    EL_BAR: { lg: "欧篮联", mins: 40, name: "巴塞罗那男篮",   short: "巴萨男篮", rec: "9-10", elo: 1528, off: 114.0, def: 114.3, pace: 75.8, efg: 0.538 },
    // === CBA Top 8 Clubs (40-Minute FIBA Rules) ===
    CBA_BJ: { lg: "CBA", mins: 40, name: "北京北汽首钢", short: "北京首钢", rec: "前列", elo: 1625, off: 115.2, def: 107.6, pace: 89.8, efg: 0.548 },
    CBA_GX: { lg: "CBA", mins: 40, name: "浙江方兴渡广厦", short: "浙江广厦", rec: "前列", elo: 1648, off: 117.0, def: 104.4, pace: 89.3, efg: 0.559 },
    CBA_SX: { lg: "CBA", mins: 40, name: "山西汾酒股份", short: "山西汾酒", rec: "前列", elo: 1606, off: 120.2, def: 114.1, pace: 95.5, efg: 0.552 },
    CBA_LN: { lg: "CBA", mins: 40, name: "辽宁本钢",     short: "辽宁本钢", rec: "前列", elo: 1598, off: 116.8, def: 108.7, pace: 91.6, efg: 0.550 },
    CBA_SH: { lg: "CBA", mins: 40, name: "上海久事大鲨鱼", short: "上海久事", rec: "前列", elo: 1585, off: 117.5, def: 109.9, pace: 93.8, efg: 0.549 },
    CBA_XJ: { lg: "CBA", mins: 40, name: "新疆伊力特",   short: "新疆男篮", rec: "前列", elo: 1580, off: 116.2, def: 108.9, pace: 93.2, efg: 0.544 },
    CBA_ZJ: { lg: "CBA", mins: 40, name: "浙江稠州金租", short: "浙江稠州", rec: "前列", elo: 1572, off: 118.4, def: 110.6, pace: 94.7, efg: 0.547 },
    CBA_GD: { lg: "CBA", mins: 40, name: "广东东阳光",   short: "广东宏远", rec: "中游", elo: 1564, off: 114.8, def: 106.5, pace: 91.2, efg: 0.545 }
  };

  const WNM_BUCKETS = [
    { key: "A1_5",  side: "away", label: "客胜1-5",   lo: -5.5,  hi: -0.5, idx: 0 },
    { key: "A6_10", side: "away", label: "客胜6-10",  lo: -10.5, hi: -5.5, idx: 1 },
    { key: "A11_15",side: "away", label: "客胜11-15", lo: -15.5, hi: -10.5,idx: 2 },
    { key: "A16_20",side: "away", label: "客胜16-20", lo: -20.5, hi: -15.5,idx: 3 },
    { key: "A21_25",side: "away", label: "客胜21-25", lo: -25.5, hi: -20.5,idx: 4 },
    { key: "A26P",  side: "away", label: "客胜26+",   lo: -Infinity, hi: -25.5,idx: 5 },
    { key: "H1_5",  side: "home", label: "主胜1-5",   lo: 0.5,   hi: 5.5,  idx: 0 },
    { key: "H6_10", side: "home", label: "主胜6-10",  lo: 5.5,   hi: 10.5, idx: 1 },
    { key: "H11_15",side: "home", label: "主胜11-15", lo: 10.5,  hi: 15.5, idx: 2 },
    { key: "H16_20",side: "home", label: "主胜16-20", lo: 15.5,  hi: 20.5, idx: 3 },
    { key: "H21_25",side: "home", label: "主胜21-25", lo: 20.5,  hi: 25.5, idx: 4 },
    { key: "H26P",  side: "home", label: "主胜26+",   lo: 25.5,  hi: Infinity, idx: 5 }
  ];

  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const logit = (p) => { const c = clamp(p, 0.005, 0.995); return Math.log(c / (1 - c)); };
  const sigmoid = (z) => 1 / (1 + Math.exp(-clamp(z, -12, 12)));

  // High-precision normal CDF via Abramowitz & Stegun erf approximation
  function normCdf(x) {
    const sign = x < 0 ? -1 : 1;
    const z = Math.abs(x) / Math.SQRT2;
    const t = 1 / (1 + 0.3275911 * z);
    const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-z * z);
    return 0.5 * (1 + sign * y);
  }
  function normPdf(x, mu, sigma) {
    const z = (x - mu) / sigma;
    return Math.exp(-0.5 * z * z) / (sigma * Math.sqrt(2 * Math.PI));
  }

  // G-001 Power De-vigging for 2-way odds (o1, o2) -> [p1, p2]
  function powerDevig2Way(o1, o2) {
    const r1 = 1 / Math.max(1.01, o1);
    const r2 = 1 / Math.max(1.01, o2);
    if (r1 + r2 <= 1.0001) return [r1 / (r1 + r2), r2 / (r1 + r2)];
    let lo = 0.5, hi = 4.0;
    for (let i = 0; i < 28; i++) {
      const mid = 0.5 * (lo + hi);
      const s = Math.pow(r1, mid) + Math.pow(r2, mid);
      if (s > 1) lo = mid; else hi = mid;
    }
    const k = 0.5 * (lo + hi);
    const p1 = Math.pow(r1, k), p2 = Math.pow(r2, k);
    return [p1 / (p1 + p2), p2 / (p1 + p2)];
  }

  function evalLgbTree(node, feats) {
    if (typeof node === "number") return node;
    return feats[node.f] <= node.th ? evalLgbTree(node.l, feats) : evalLgbTree(node.r, feats);
  }
  function evalCatOblivious(tree, feats) {
    let idx = 0;
    for (let i = 0; i < tree.splits.length; i++) {
      if (feats[tree.splits[i].f] > tree.splits[i].th) idx |= (1 << i);
    }
    return tree.leaves[idx] || 0;
  }

  function grade(r,l,h) {
    const ft=r.sport==='FTB', home=ft?l:h,away=ft?h:l,d=home-away;
    if(![l,h].every(x=>Number.isInteger(x)&&x>=0&&x<=(ft?99:500))||(!ft&&(l===h||!l||!h)))return null;
    if(r.ruleKind==='BKT_TOT')return l+h===r.line?null:r.pickSide==='over'?l+h>r.line:l+h<r.line;
    if(r.ruleKind==='BKT_WNM'){const b=WNM_BUCKETS.find(i=>i.key===r.margin);return b?d>b.lo&&d<b.hi:null;}
    if(!['BKT_HDC','BKT_ML','FTB_HHAD','FTB_HAD'].includes(r.ruleKind))return null;
    const gap=d+Number(r.line||0);
    if(!ft&&gap===0)return null;
    return r.pickSide===(gap===0?'draw':gap>0?'home':'away');
  }

  // Cloud and phone always evaluate the same per-match inputs. Never revive a
  // serialized decision before the current feed has actually been downloaded.
  const confirmedMarkets=new WeakMap();
  const validSP=v=>Number.isFinite(v)&&v>1&&v<10000;
  function quoteFacts(x){
    return JSON.stringify([x.sport,x.saleYmd,x.matchYmd,x.time,x.code,x.homeKey,x.awayKey,x.fetchedAt,x.expiresAt,x.saleEnd,
      x.quoteSource,x.verifiedBy,x.verifiedPools,x.pools,x.singles,x.closed,x.conflict,x.disputedExtras,x.spH,x.spD,x.spA,
      x.rqLine,x.spHhad,x.spAway,x.spHome,x.spHdcLine,x.spHdcAway,x.spHdcHome,x.spTotLine,x.spOver,x.spUnder,x.otherSP?.WNM]);
  }
  function clearQuote(m,ft){
    confirmedMarkets.delete(m);
    Object.assign(m,{available:[],singles:[],singleAll:false,inputs:null,hasRealMargins:false,manual:false,noPrice:true,
      official:false,quoteSource:'',expiresAt:'',saleEnd:'',fetchedAt:'',saleClosed:false,conflict:false,withdrawn:false});
    // Zero is the missing-value sentinel, never an offered price.
    if(ft)Object.assign(m,{spHad:[0,0,0],spHhad:[0,0,0],sharpHad:[0,0,0],rqLine:0,
      alphaH:1,betaH:1,alphaA:1,betaA:1,steam30m:0});
    else Object.assign(m,{spMlAway:0,spMlHome:0,spHdcAway:0,spHdcHome:0,spOver:0,spUnder:0,spTotLine:0,
      spHdcLine:0,sharpMlAway:0,sharpMlHome:0,sharpHdcLine:0,sharpTotLine:0,sharpHdcAway:0,
      sharpHdcHome:0,sharpOver:0,sharpUnder:0,restDiff:0,wnmSpHome:Array(6).fill(0),wnmSpAway:Array(6).fill(0)});
  }
  function marketValues(m){
    return JSON.stringify([m.code,m.saleYmd,m.matchYmd,m.time,m.eventId,m.homeName||m.home,m.awayName||m.away,
      m.spHad,m.spHhad,m.rqLine,m.sharpHad,m.steam30m,m.alphaH,m.betaH,m.alphaA,m.betaA,
      m.spMlAway,m.spMlHome,m.spHdcAway,m.spHdcHome,m.spHdcLine,m.spTotLine,m.spOver,m.spUnder,
      m.sharpMlAway,m.sharpMlHome,m.sharpHdcLine,m.sharpTotLine,m.sharpHdcAway,m.sharpHdcHome,
      m.sharpOver,m.sharpUnder,m.wnmSpHome,m.wnmSpAway,m.available,m.singles,m.inputs,m.quoteSource,m.fetchedAt,m.expiresAt,m.saleEnd]);
  }
  function applyQuote(m,x,inputs){
    const ft=x.sport==='FTB';
    clearQuote(m,ft);
    const allowed=[];
    function take(pool,values,sides,assign){
      if(!Array.isArray(values)||values.length!==sides.length||!values.every(validSP))return;
      assign();
      for(const s of sides)allowed.push(pool+'_'+s);
    }
    if(ft){
      take('HAD',[x.spH,x.spD,x.spA],'HDA',()=>{m.spHad=[x.spH,x.spD,x.spA];m.sharpHad=m.spHad.slice()});
      if(inputs?.ref?.had?.length===3&&inputs.ref.had.every(validSP))m.sharpHad=inputs.ref.had.slice();
      if(Number.isInteger(x.rqLine)&&x.rqLine)take('HHAD',x.spHhad,'HDA',()=>{m.spHhad=x.spHhad.slice();m.rqLine=x.rqLine});
    }else{
      take('MNL',[x.spHome,x.spAway],'HA',()=>{m.spMlHome=x.spHome;m.spMlAway=x.spAway});
      if(Number.isFinite(x.spHdcLine)&&x.spHdcLine)take('HDC',[x.spHdcHome,x.spHdcAway],'HA',()=>{
        m.spHdcHome=x.spHdcHome;m.spHdcAway=x.spHdcAway;m.spHdcLine=x.spHdcLine});
      if(x.spTotLine>0&&Number.isFinite(x.spTotLine))take('HILO',[x.spOver,x.spUnder],'OU',()=>{
        m.spOver=x.spOver;m.spUnder=x.spUnder;m.spTotLine=x.spTotLine});
      const margins=x.otherSP?.WNM;
      m.hasRealMargins=!!margins&&!x.disputedExtras?.includes('WNM')&&['1','0'].every(prefix=>
        [1,2,3,4,5,6].every(i=>validSP(margins[prefix+i])));
      if(m.hasRealMargins){
        m.wnmSpAway=[1,2,3,4,5,6].map(i=>margins['1'+i]);
        m.wnmSpHome=[1,2,3,4,5,6].map(i=>margins['0'+i]);
        if(x.quoteSource==='中国体彩'||x.verifiedExtras?.includes('WNM'))
          allowed.push(...WNM_BUCKETS.map(b=>'WNM_'+b.key));
      }
      const r=inputs?.ref;
      if(r){
        m.sharpMlAway=r.away;m.sharpMlHome=r.home;m.sharpHdcLine=r.line;m.sharpTotLine=r.total;
      }
    }
    const singles=allowed.filter(k=>x.singles?.includes(k.split('_')[0]));
    Object.assign(m,{code:x.code,sport:x.sport,time:x.time,matchYmd:x.matchYmd,saleYmd:x.saleYmd,
      quoteSource:x.quoteSource||'',official:x.quoteSource==='中国体彩',inputs,available:allowed,singles,
      singleAll:!!allowed.length&&singles.length===allowed.length,expiresAt:x.expiresAt,fetchedAt:x.fetchedAt,
      saleEnd:x.saleEnd,saleClosed:!!x.closed,pendingSP:false,conflict:!!(x.conflict||x.fixtureMismatch||
        x.unconfirmedByPrimary||x.disputedExtras?.length),noPrice:!allowed.length||!!x.conflict});
  }
  function scoreRule(code,m){
    const [kind,arg]=code.split('_'),key=code.slice(4);
    const b=WNM_BUCKETS.find(i=>i.key===key);
    const ruleKind=({HAD:'FTB_HAD',HHAD:'FTB_HHAD',MNL:'BKT_ML',HDC:'BKT_HDC',HILO:'BKT_TOT',WNM:'BKT_WNM'})[kind];
    return {sport:kind==='HAD'||kind==='HHAD'?'FTB':'BKT',ruleKind,
      pickSide:kind==='WNM'?b?.side:({A:'away',H:'home',D:'draw',O:'over',U:'under'})[arg],
      line:kind==='HDC'?m.spHdcLine:kind==='HHAD'?m.rqLine:kind==='HILO'?m.spTotLine:0,
      margin:kind==='WNM'?key:''};
  }
  function dataIssue(m,ft,now){
    if(m.inPlay||m.finished||m.closed||m.saleClosed)return '已开赛或停售';
    if(m.conflict)return '报价或场次存在冲突';
    if(m.manual||m.isCustom)return '手动试算，未获云端核对';
    if(m.pendingSP)return '待报价';
    if(m.withdrawn)return '报价已撤回或过期';
    if(!m.quoteSource)return '仅供参考，缺少本场实时报价';
    const certified=confirmedMarkets.get(m);
    if(!(certified?.engine&&certified.archived)&&!(Date.parse(m.fetchedAt)<=now+60000&&Date.parse(m.fetchedAt)>now-3600000&&
        Date.parse(m.expiresAt)>now&&Date.parse(m.saleEnd)>now&&
        Date.parse(m.matchYmd+'T'+m.time.slice(-5)+':00+08:00')>now))return '报价已截止、过期或时间未确认';
    if(m.noPrice)return '缺少有效报价';
    const i=m.inputs;
    if(!i)return '本场数据尚未核对';
    if(i.issue)return i.issue;
    const required=ft?['HAD','HHAD']:['MNL','HDC','HILO'];
    const checked=certified?.engine&&certified.archived&&certified.studyPools||i.verified;
    if(!required.every(p=>m.available.includes(p+'_'+(p==='HILO'?'O':'H'))&&checked.includes(p)))
      return '玩法缺项或未交叉核实';
    const hist=i.history;
    if(hist?.issue)return hist.issue;
    if(!hist||hist.source!=='ESPN'||!(hist.home?.n>=5&&hist.away?.n>=5)||
       ![hist.meanHome,hist.meanAway].every(v=>Number.isFinite(v)&&v>0)||!i.home||!i.away)
      return '双方历史数据不足';
    if(!ft&&(!i.home||!i.away||!i.ref))return '缺少本场独立篮球数据';
    return '';
  }
  function applyGate(c,bucket,m){
    const g=state.dynamicGates?.[bucket],cloud=m.inputs?.gates?.[bucket];
    c.rawProb=c.prob;c.bucket=bucket;c.gate=Math.max(.045,g?.currentGate||0,cloud?.currentGate||0);
    c.prob=clamp(c.rawProb*Math.min(g?.confMult||1,cloud?.confMult||1),0,1);
    c.breakeven=validSP(c.sp)?1/c.sp:1;c.ev=c.prob*c.sp-1;
    c.quoted=!!m.available?.includes(c.code)&&validSP(c.sp);
    c.singleOk=!!m.singles?.includes(c.code);
    c.passes=false;
  }
  const rankPick=(a,b)=>Number(b.passes)-Number(a.passes)||Number(b.quoted!==false)-Number(a.quoted!==false)||b.ev-a.ev;
  function decide(m,candidates,score,probabilities,tie=false){
    const ft=!!m.homeName, certified=confirmedMarkets.get(m);
    const now=certified?.now??Date.now();
    let why=dataIssue(m,ft,now);
    if(!why&&(!certified||certified.snapshot!==marketValues(m)))why='数据更新中，等待重新核对';
    const [l,r]=score;
    const side=Math.sign(ft?l-r:r-l);
    const max=Math.max(...probabilities);
    const likely=ft?[1,0,-1][probabilities.indexOf(max)]:[1,-1][probabilities.indexOf(max)];
    if(!why&&(!Number.isFinite(max)||!score.every(Number.isInteger)||(!ft&&(!side||l<1||r<1))||
        probabilities.filter(v=>v===max).length!==1||likely!==side))why='比分与胜负概率方向不一致';
    if(!why&&max-probabilities.slice().sort((a,b)=>b-a)[1]<.025)why='胜负概率优势不明显';
    if(!why&&ft&&tie)why='比分并列';
    if(!why&&ft&&m.inputs.ref?.had){
      const odds=m.inputs.ref.had,low=Math.min(...odds);
      if(odds.filter(v=>v===low).length!==1||[1,0,-1][odds.indexOf(low)]!==side)
        why='独立胜平负数据与预测方向不同';
    }
    if(!why&&!ft&&m.inputs.ref&&Math.sign(m.inputs.ref.away-m.inputs.ref.home)!==side)
      why='独立胜负数据与预测方向不同';
    const ranked=candidates.filter(c=>c.quoted&&Number.isFinite(c.ev)&&c.ev>=c.gate).sort(rankPick);
    const pick=ranked[0];
    if(!why&&!pick)why='未达到当前入选门槛';
    if(!why&&ranked.length>1&&Math.abs(pick.ev-ranked[1].ev)<1e-9)why='多个方向并列';
    if(!why){
      const pool=pick.code.split('_')[0];
      if(!(certified.engine&&certified.archived&&certified.studyPools||m.inputs.verified).includes(pool))why='该玩法尚未核对';
      else if(!Number.isFinite(pick.prob-pick.breakeven)||pick.prob-pick.breakeven<.025)why='预估胜率优势不足';
      else if((pool==='HDC'||pool==='HILO')&&pick.rawProb<=.5)why='首选玩法与概率方向不一致';
      else if(grade(scoreRule(pick.code,m),l,r)!==true)why='预测比分不支持首选玩法';
    }
    if(!why&&!certified.engine){
      const audit=certified.audit;
      if(!audit||audit.pick!==pick.code||audit.score.join(':')!==score.join(':'))
        why=audit?.reason||'本机试算与云端结论不一致';
    }
    if(!why)pick.passes=true;
    for(const c of candidates){c.reason=why;c.projection=score.join(':');}
    return why;
  }

  function powerDevig3Way(oH, oD, oA) {
    const r = [1 / Math.max(1.02, oH), 1 / Math.max(1.02, oD), 1 / Math.max(1.02, oA)];
    let lo = 0.5, hi = 4.0;
    for (let i = 0; i < 28; i++) {
      const mid = 0.5 * (lo + hi);
      const sum = Math.pow(r[0], mid) + Math.pow(r[1], mid) + Math.pow(r[2], mid);
      if (sum > 1) lo = mid; else hi = mid;
    }
    const k = 0.5 * (lo + hi);
    const p = r.map(x => Math.pow(x, k));
    const s = p[0] + p[1] + p[2];
    return [p[0] / s, p[1] / s, p[2] / s];
  }

  function computeFootballPickSummary(fm) {
    const tun = (state.ftbTuner && state.ftbTuner[fm.id]) || {};
    const neutral={elo:1500,off:1,def:1};
    const teamH=fm.inputs?.home||neutral,teamA=fm.inputs?.away||neutral;
    const strength=clamp((teamH.elo-teamA.elo)/3200,-.10,.10);
    let aH=fm.alphaH*teamH.off*(1+strength), bH=fm.betaH*teamH.def, aA=fm.alphaA*teamA.off*(1-strength), bA=fm.betaA*teamA.def;
    if (tun.hOut) { aH *= 0.86; bH *= 1.08; }
    if (tun.aOut) { aA *= 0.86; bA *= 1.08; }
    const [pH0, pD0, pA0] = powerDevig3Way(fm.sharpHad[0], fm.sharpHad[1], fm.sharpHad[2]);
    // Dixon-Coles 8x8 bivariate Poisson grid
    const lamH = 1.38 * aH * bA * 1.08;
    const lamA = 1.18 * aA * bH;
    const pois = (lam, k) => {
      let lp = -lam + k * Math.log(Math.max(1e-6, lam));
      for (let i = 2; i <= k; i++) lp -= Math.log(i);
      return Math.exp(lp);
    };
    let dcH = 0, dcD = 0, dcA = 0;
    let ttgBins = [0, 0, 0, 0, 0, 0, 0, 0]; // 0, 1, 2, 3, 4, 5, 6, 7+
    let scoreCells = [];
    const rho = -0.11;
    let totalMass = 0;
    for (let h = 0; h <= 7; h++) {
      for (let a = 0; a <= 7; a++) {
        let tau = 1.0;
        if (h === 0 && a === 0) tau = 1 - lamH * lamA * rho;
        else if (h === 0 && a === 1) tau = 1 + lamH * rho;
        else if (h === 1 && a === 0) tau = 1 + lamA * rho;
        else if (h === 1 && a === 1) tau = 1 - rho;
        const p = Math.max(0, pois(lamH, h) * pois(lamA, a) * tau);
        totalMass += p;
        if (h > a) dcH += p; else if (h === a) dcD += p; else dcA += p;
        scoreCells.push({ score: `${h}:${a}`, h, a, p });
      }
    }
    dcH /= totalMass; dcD /= totalMass; dcA /= totalMass;

    // G-001 + G-008 Prior-anchored fusion + 30-min steam velocity boost
    const formWeight=.14*(fm.inputs?.formScale||1);
    const rawTuneH = (tun.aOut ? 0.045 : 0) - (tun.hOut ? 0.045 : 0);
    const tuneShiftH = 0.08 * Math.tanh(rawTuneH / 0.08);
    let fH = clamp((1-formWeight)*pH0 + formWeight*dcH + (fm.rqLine < 0 ? fm.steam30m : -fm.steam30m * 0.4) + tuneShiftH, 0.04, 0.92);
    let fA = clamp((1-formWeight)*pA0 + formWeight*dcA + (fm.rqLine > 0 ? fm.steam30m : 0) - tuneShiftH * 0.85, 0.04, 0.92);
    let fD = Math.max(0.08, 1 - fH - fA);
    const normS = fH + fD + fA;
    fH /= normS; fD /= normS; fA /= normS;

    // Preserve each conditional score distribution. All markets and the most
    // likely exact score now use one grid. Never select a score to fit a pick.
    const hhadProbs=[0,0,0];
    for(const c of scoreCells){
      const diff=c.h-c.a, adjusted=diff+fm.rqLine;
      c.p*= (diff>0?fH/dcH:diff<0?fA/dcA:fD/dcD)/totalMass;
      c.estSp=Number(clamp(0.88/Math.max(0.012,c.p),5.5,65).toFixed(1));
      ttgBins[Math.min(7,c.h+c.a)]+=c.p;
      hhadProbs[adjusted>0?0:adjusted<0?2:1]+=c.p;
    }
    scoreCells.sort((a,b)=>b.p-a.p);
    const cands = [
      {
        pool: "足球胜平负", label: `主胜（${fm.homeName}赢）`, sp: fm.spHad[0], prob: fH,
        shopWords: `${fm.code} 竞彩足球 胜平负 · 买【主胜（${fm.homeName}赢）】`,
        winRule: `90分钟常规时间（含伤停补时，不含加时）结束，只要 **${fm.homeName}进球比${fm.awayName}多**（如 1:0、2:1），即命中。`
      },
      {
        pool: "足球胜平负", label: `平局（双方打平）`, sp: fm.spHad[1], prob: fD,
        shopWords: `${fm.code} 竞彩足球 胜平负 · 买【平局】`,
        winRule: `90分钟结束双方战成平手（如 0:0、1:1、2:2），即命中。`
      },
      {
        pool: "足球胜平负", label: `主负（客队${fm.awayName}赢）`, sp: fm.spHad[2], prob: fA,
        shopWords: `${fm.code} 竞彩足球 胜平负 · 买【主负（支持客队 ${fm.awayName}赢）】`,
        winRule: `90分钟结束，只要客队 **${fm.awayName}进球比${fm.homeName}多**（如 0:1、1:2、0:2），即命中。`
      }
    ];
    if (fm.rqLine === -1) {
      const pExact1 = hhadProbs[1];
      cands.push({
        pool: "足球让球(-1)", label: `让球平（${fm.homeName}刚好赢1球）`, sp: fm.spHhad[1], prob: pExact1,
        shopWords: `${fm.code} 竞彩足球 让球(-1) · 买【让平（${fm.homeName}刚好净胜1球）】`,
        winRule: `90分钟结束，**${fm.homeName}刚好只比${fm.awayName}多进 1 个球**（如 1:0、2:1、3:2），即命中。`
      });
    } else if (fm.rqLine === 1) {
      const pAwayBlow = hhadProbs[2];
      const pAwayExact1 = hhadProbs[1];
      cands.push({
        pool: "足球让球(+1)", label: `让球负（客队${fm.awayName}净胜2球+）`, sp: fm.spHhad[2], prob: pAwayBlow,
        shopWords: `${fm.code} 竞彩足球 让球(+1) · 买【让负（${fm.awayName}赢2球及以上）】`,
        winRule: `90分钟结束，客队 **${fm.awayName}至少净胜 ${fm.homeName} 2 个球**（如 0:2、1:3），即命中。`
      });
      cands.push({
        pool: "足球让球(+1)", label: `让球平（客队${fm.awayName}刚好小胜1球）`, sp: fm.spHhad[1], prob: pAwayExact1,
        shopWords: `${fm.code} 竞彩足球 让球(+1) · 买【让平（${fm.awayName}刚好赢1球）】`,
        winRule: `90分钟结束，强队 **${fm.awayName}客场刚好只赢 1 个球**（如 0:1、1:2），即命中。`
      });
    }
    cands.forEach((c,i)=>{
      c.code=['HAD_H','HAD_D','HAD_A',fm.rqLine===1?'HHAD_A':'HHAD_D','HHAD_D'][i];
      applyGate(c,i>=3?'ftb_hhad':'ftb_had',fm);
    });
    const projection=[scoreCells[0].h,scoreCells[0].a];
    const reason=decide(fm,cands,projection,[fH,fD,fA],scoreCells[0].p===scoreCells[1].p);
    cands.sort(rankPick);
    return { projection,reason,best: cands[0], cands, lamH, lamA, pH0, pD0, pA0, fH, fD, fA, hhadProbs, ttgBins, topScores: scoreCells.slice(0, 6) };
  }

  function scoreDistribution(center,total,sd,st,home,line,limit){
    // The largest absolute margin must still leave each team at least a point.
    const mu=clamp(Number(total)||200,40,440);
    const radius=Math.min(100,Math.floor(mu*.55));
    const m=clamp(center||0,-radius+1,radius-1);
    const t=[0,1].map(parity=>{
      let z=0,over=0,under=0,mean=0;
      for(let n=Math.max(radius+2,Math.floor(mu-6*st));n<=mu+6*st;n++){
        if(n%2!==parity)continue;
        const mass=normPdf(n,mu,st);
        z+=mass;mean+=mass*n;
        if(n>limit)over+=mass;
        if(n<limit)under+=mass;
      }
      return {over:over/z,under:under/z,mean:mean/z};
    });
    const out={margins:Array(12).fill(0),homeHdcProb:0,awayHdcProb:0,homeWinProb:0,
               awayWinProb:0,overProb:0,underProb:0,expectedTotal:0,fusedMarginMean:0};
    for(const sign of [-1,1]){
      let z=0;
      const weights=[];
      for(let k=1;k<=radius;k++){
        const w=normPdf(sign*k,m,sd);
        weights.push(w);z+=w;
      }
      const target=sign===1?home:1-home;
      for(let k=1;k<=radius;k++){
        const w=target*weights[k-1]/z, d=sign*k, a=t[k%2];
        if(d>0)out.homeWinProb+=w;else out.awayWinProb+=w;
        if(d+line>0)out.homeHdcProb+=w;
        if(d+line<0)out.awayHdcProb+=w;
        out.margins[(sign===1?6:0)+Math.min(5,Math.floor((k-1)/5))]+=w;
        out.fusedMarginMean+=w*d;out.expectedTotal+=w*a.mean;
        out.overProb+=w*a.over;out.underProb+=w*a.under;
      }
    }
    return out;
  }

  function computeMatchQuant(m) {
    const tA = m.inputs?.away || state.teams[m.away] || INITIAL_TEAMS.SAS;
    const tH = m.inputs?.home || state.teams[m.home] || INITIAL_TEAMS.NYK;
    const tun = state.tuner[m.id] || {};

    const gameMins = m.inputs ? tH.mins : m.mins || tH.mins || 48;
    const isFiba40 = gameMins === 40;

    // Apply raw lineup multipliers + Player-Level EPM net impact & 3PT Variance Expansion!
    let offA = tA.off, defA = tA.def, paceA = tA.pace;
    let offH = tH.off, defH = tH.def, paceH = tH.pace;
    if (tun.aStar) { offA *= 0.935; paceA *= 0.985; }
    if (tun.aRim)  { defA *= 1.055; }
    if (tun.aB2b)  { offA *= 0.965; defA *= 1.032; paceA *= 0.975; }
    if (tun.hStar) { offH *= 0.935; paceH *= 0.985; }
    if (tun.hRim)  { defH *= 1.055; }
    if (tun.hB2b)  { offH *= 0.965; defH *= 1.032; paceH *= 0.975; }
    // Player-level EPM delta (e.g. -6.5 pts/100 poss when MVP late-scratches, split 70% offense / 30% defense)
    const aEpm = Number(tun.aEpm || 0); // <= 0
    const hEpm = Number(tun.hEpm || 0); // <= 0
    offA += aEpm * 0.70; defA -= aEpm * 0.30;
    offH += hEpm * 0.70; defH -= hEpm * 0.30;

    // Baseline untuned expected points (Dean Oliver additive efficiency vs league avg)
    const LG_ORTG = isFiba40 ? 112.5 : 113.2;
    const basePace = 0.5 * (tA.pace + tH.pace);
    const HCA = isFiba40 ? 2.85 : 2.45;
    const baseMuH = (basePace / 100) * (tH.off + tA.def - LG_ORTG) + 0.5 * HCA + 0.5 * (m.restDiff || 0);
    const baseMuA = (basePace / 100) * (tA.off + tH.def - LG_ORTG) - 0.5 * HCA - 0.5 * (m.restDiff || 0);

    // Tuned expected points
    const livePace = 0.5 * (paceA + paceH);
    const rawMuH = (livePace / 100) * (offH + defA - LG_ORTG) + 0.5 * HCA + 0.5 * (m.restDiff || 0);
    const rawMuA = (livePace / 100) * (offA + defH - LG_ORTG) - 0.5 * HCA - 0.5 * (m.restDiff || 0);

    const varMult = tun.highVar ? 1.12 : 1.0;
    const sigmaMargin = (isFiba40 ? 9.85 : 11.85) * varMult;
    const sigmaTotal = (isFiba40 ? 12.80 : 15.60) * varMult;

    // 1. G-001 Power De-vigged Sharp Priors
    const [priorAwayMl, priorHomeMl] = powerDevig2Way(m.sharpMlAway, m.sharpMlHome);
    const [priorAwayHdcSharp, priorHomeHdcSharp] = m.sharpHdcAway&&m.sharpHdcHome ? powerDevig2Way(m.sharpHdcAway,m.sharpHdcHome) : [.5,.5];
    const [priorOverSharp, priorUnderSharp] = m.sharpOver&&m.sharpUnder ? powerDevig2Way(m.sharpOver,m.sharpUnder) : [.5,.5];
    const [spImpAwayMl, spImpHomeMl] = powerDevig2Way(m.spMlAway, m.spMlHome);

    // 2. Top-10 Clean Residual Features
    const baseMargin = baseMuH - baseMuA;
    const baseTot = baseMuH + baseMuA;
    const gaussHomeWinBase = 1 - normCdf(-baseMargin / sigmaMargin);
    // OT probability when regulation tie window [-0.9, +0.9] occurs (~4.5% - 6.4% realistic NBA OT rate)
    const otProb = clamp(normCdf((0.92 - baseMargin) / sigmaMargin) - normCdf((-0.92 - baseMargin) / sigmaMargin), 0.022, 0.075);
    const otInflatedBaseTot = baseTot + otProb * 23.0;
    const gaussOverBase = 1 - normCdf((m.sharpTotLine - otInflatedBaseTot) / sigmaTotal);

    // G-002 25% Regressed Elo win prob
    const regEloH = 1500 + 0.75 * (tH.elo - 1500) + 55;
    const regEloA = 1500 + 0.75 * (tA.elo - 1500);
    const eloHomeProb = 1 / (1 + Math.pow(10, (regEloA - regEloH) / 400));

    const b2bDiff = (m.restDiff || 0) + (tun.aB2b ? 1 : 0) - (tun.hB2b ? 1 : 0);
    const feats = [
      logit(gaussOverBase) - logit(priorOverSharp),                 // 0: pace_tot_res_logit
      logit(eloHomeProb) - logit(priorHomeMl),                      // 1: feat_reg_elo_vs_mkt_res
      priorAwayMl - spImpAwayMl,                                    // 2: feat_book_disp_away (sharp away prob > sporttery away implied)
      priorHomeHdcSharp - 0.5,                                      // 3: feat_hdc_cover_prob
      logit(gaussHomeWinBase) - logit(priorHomeMl),                 // 4: gauss_margin_res_logit
      ((tH.off - tH.def) - (tA.off - tA.def)) / 10.0,               // 5: feat_netrtg15_clean_diff
      priorHomeMl - spImpHomeMl,                                    // 6: feat_book_disp_home
      m.sharpTotLine - m.spTotLine,                                 // 7: feat_hilo_line_lag
      (tH.efg - tA.efg),                                            // 8: feat_reb_efg10_diff
      b2bDiff                                                       // 9: feat_b2b_fatigue_diff
    ];

    // 3. Evaluate Native JS Trees (G-008 Convex Residual Pooling)
    const tb = state.treeBundle || DEFAULT_TREE_BUNDLE;
    let lgbSum = 0;
    (tb.lgb_trees || []).forEach(t => { lgbSum += evalLgbTree(t, feats); });
    const lgbAvg = (tb.lgb_trees && tb.lgb_trees.length) ? lgbSum / tb.lgb_trees.length : 0;

    let catSum = 0;
    (tb.cat_trees || []).forEach(t => { catSum += evalCatOblivious(t, feats); });
    const catAvg = (tb.cat_trees && tb.cat_trees.length) ? catSum / tb.cat_trees.length : 0;

    const treeDeltaLogit = (tb.w_lgb || 0.028) * lgbAvg * 3.2 + (tb.w_cat || 0.028) * catAvg * 3.2;

    // Bounded ±8% tanh Lineup Micro-Tuner delta
    const rawMarginShift = (rawMuH - rawMuA) - baseMargin;
    const rawProbShift = (1 - normCdf(-(baseMargin + rawMarginShift) / sigmaMargin)) - gaussHomeWinBase;
    const capBound = (Math.abs(aEpm) > 0.1 || Math.abs(hEpm) > 0.1) ? 0.11 : 0.08;
    const boundedTunerProbShift = capBound * Math.tanh(rawProbShift / capBound);

    // Final Moneyline True Probabilities (anchored on priorHomeMl + tree residual + bounded tuner + optional external AI blend)
    let homeWinProb = clamp(sigmoid(tb.w0 * logit(priorHomeMl) + treeDeltaLogit) + boundedTunerProbShift, 0.03, 0.97);
    const form=m.inputs?.history;
    if(Number.isFinite(form?.meanHome)&&Number.isFinite(form?.meanAway)){
      const chance=normCdf((form.meanHome-form.meanAway)/sigmaMargin);
      homeWinProb+=clamp(.10*(m.inputs.formScale||1)*(chance-homeWinProb),-.035,.035);
    }
    if (typeof tun.extHomeProb === "number" && !isNaN(tun.extHomeProb) && tun.extHomeProb > 0 && tun.extHomeProb < 1) {
      homeWinProb = clamp(0.75 * homeWinProb + 0.25 * tun.extHomeProb, 0.03, 0.97);
    }
    const marginCenter=.58*(-m.sharpHdcLine+(priorHomeHdcSharp-.5)*8.2)
      +.42*(baseMargin+rawMarginShift*.80)+treeDeltaLogit*4.2;
    // 5. Total Points (HILO) True Probabilities with OT Tail & Total Oblivious Trees
    let totTreeSum = 0;
    const totTrees = tb.tot_cat_trees || DEFAULT_TREE_BUNDLE.tot_cat_trees;
    totTrees.forEach(t => { totTreeSum += evalCatOblivious(t, feats); });
    const totDeltaLogit = 0.032 * (totTreeSum / Math.max(1, totTrees.length)) * 2.8;

    const liveTotShift = (rawMuH + rawMuA) - baseTot;
    // Account for Sporttery line lag vs sharp line (each 1 pt difference ~ 2.55% around median)
    const totalCenter=.62*m.sharpTotLine+.38*(otInflatedBaseTot+liveTotShift)
      +sigmaTotal*(logit(priorOverSharp)+totDeltaLogit)/1.65;
    // P(margin, total) = P(margin) P(total | parity). Equal parity guarantees
    // integer scores. Exclude ties after OT. Integrate the joint distribution
    // analytically over each parity instead of building thousands of DOM cells.
    const dist=scoreDistribution(marginCenter,totalCenter,sigmaMargin,sigmaTotal,homeWinProb,
                                 m.spHdcLine,m.spTotLine);
    const {fusedMarginMean,expectedTotal,homeHdcProb,awayHdcProb,overProb,underProb}=dist;
    homeWinProb=dist.homeWinProb;
    const awayWinProb=dist.awayWinProb;
    const wnmList=WNM_BUCKETS.map((b,i)=>{
      const prob=dist.margins[i];
      const sp=(b.side==='away'?m.wnmSpAway:m.wnmSpHome)[b.idx];
      return {key:b.key,side:b.side,label:b.label,prob,sp,ev:prob*sp-1};
    });

    // 7. Collect All Candidate Plays & Find Best Play for Match Verdict
    const candidates = [
      { pool: "胜负", code: "MNL_A", label: `客胜 (${tA.short})`, prob: awayWinProb, sp: m.spMlAway, singleOk: m.singleAll },
      { pool: "胜负", code: "MNL_H", label: `主胜 (${tH.short})`, prob: homeWinProb, sp: m.spMlHome, singleOk: m.singleAll },
      { pool: "让分", code: "HDC_A", label: `让分主负 (客${m.spHdcLine > 0 ? "-" + m.spHdcLine : "+" + Math.abs(m.spHdcLine)})`, prob: awayHdcProb, sp: m.spHdcAway, singleOk: m.singleAll },
      { pool: "让分", code: "HDC_H", label: `让分主胜 (主${m.spHdcLine > 0 ? "+" + m.spHdcLine : m.spHdcLine})`, prob: homeHdcProb, sp: m.spHdcHome, singleOk: m.singleAll },
      { pool: "大小分", code: "HILO_O", label: `大分 (>${m.spTotLine})`, prob: overProb, sp: m.spOver, singleOk: m.singleAll },
      { pool: "大小分", code: "HILO_U", label: `小分 (<${m.spTotLine})`, prob: underProb, sp: m.spUnder, singleOk: m.singleAll }
    ];
    wnmList.forEach(w => {
      if (w.prob >= 0.085) { // G-004 filter extreme tiny tail slices from main recommendations
        candidates.push({ pool: "胜分差", code: "WNM_" + w.key, label: `胜分差·${w.label}`, prob: w.prob, sp: w.sp, singleOk: true });
      }
    });
    candidates.forEach(c=>applyGate(c,c.pool==='让分'?'bkt_hdc':c.pool==='胜负'?'bkt_ml':'',m));
    const projection=[Math.round((expectedTotal-fusedMarginMean)/2),Math.round((expectedTotal+fusedMarginMean)/2)];
    const reason=decide(m,candidates,projection,[homeWinProb,awayWinProb]);
    const sortedMain=candidates.filter(c=>c.pool!=='胜分差').sort(rankPick);
    const bestAll=candidates.slice().sort(rankPick)[0];
    const bestPrimary=sortedMain[0].passes?sortedMain[0]:bestAll;

    return {
      projection,reason,tA, tH, gameMins, isFiba40, sigmaTotal, livePace,
      expAwayPts: expectedTotal * 0.5 - fusedMarginMean * 0.5,
      expHomePts: expectedTotal * 0.5 + fusedMarginMean * 0.5,
      fusedMarginMean, expectedTotal, sigmaMargin, otProb,
      priorAwayMl, priorHomeMl, priorAwayHdcSharp, priorHomeHdcSharp, priorOverSharp, priorUnderSharp,
      awayWinProb, homeWinProb, awayHdcProb, homeHdcProb, overProb, underProb,
      boundedTunerProbShift, treeDeltaLogit, feats,
      wnmList, candidates, bestPrimary
    };
  }
  // END SHARED MODEL

// Command-line adapter. Only structured feed data is passed on stdin.
const state={tuner:{},ftbTuner:{},teams:INITIAL_TEAMS,dynamicGates:{}};
function context(x,g,v,listed,profile,now,archived=false){
  const ft=x.sport==='FTB', h=x.homeKey,a=x.awayKey;
  const elo=ft?v.ftbEloOffsets:v.teamEloOffsets;
  const ratings=ft?v.ftbRatings:v.bktRatings;
  const scale=v.validatedScales?.[x.sport];
  const formScale=[.5,1,1.5].includes(scale)?scale:1;
  const today=new Date(now+8*3600000).toISOString().slice(0,10);
  const history=profile&&profile.homeKey===h&&profile.awayKey===a&&(
    (profile.source==='ESPN'&&g&&profile.league===g.league&&profile.eventId===g.eventId&&
     profile.before===today&&profile.before<=x.matchYmd)||
    (!ft&&profile.source==='竞彩网'&&profile.issue&&profile.league===listed?.league&&profile.asOf===today)
  )?profile:null;
  const team=k=>{
    if(!history||history.issue||!g)return null;
    const p=ratings?.[k],e=elo?.[k];
    const mean=k===h?history.meanHome:history.meanAway;
    if(!Number.isFinite(mean)||mean<=0)return null;
    if(ft){
      // League form already includes both attacks and both defences.
      return {elo:1500+clamp(e||0,-80,80),off:mean/(k===h?1.38*1.08:1.18),def:1};
    }
    const t=INITIAL_TEAMS[k];
    if(!t||t.lg!=='NBA'||!g||!g.sharpTotLine||!Number.isFinite(g.sharpHdcLine))return null;
    // Center the prior at the independent current spread and total. A neutral
    // residual must not mechanically favour the underdog on large spreads.
    const center=(g.sharpTotLine+(k===h?-1:1)*(g.sharpHdcLine+2.45))/2;
    const delta=clamp(mean-(center+(k===h?1:-1)*2.45/2),-8,8);
    const r=k===h?history.home:history.away;
    return {name:t.name,short:t.short,rec:r.w+'胜'+r.l+'负',mins:48,elo:1500+(e||0),
            off:center+.25*formScale*delta+.5*(p?.off||0),def:113.2+.5*(p?.defense||0),pace:100,efg:.5};
  };
  let issue='';
  if(!listed||listed.state!=='priced'||listed.time!==x.time||listed.matchYmd!==x.matchYmd||
     listed.homeKey!==h||listed.awayKey!==a)issue='独立赛程或主客队尚未匹配';
  else if(!g||(!archived&&(g.phase!=='pre'||g.completed))||g.time!==x.time||!g.eventId)
    issue=history?.issue||'缺少同一场赛前数据';
  else if(!ft&&g.seasonType===1)issue='季前赛，观望';
  const verified=x.quoteSource==='中国体彩'?[...x.pools,...Object.keys(x.otherSP||{})]:
    x.verifiedBy&&x.verifiedBy!==x.quoteSource?[...(x.verifiedPools||[]),...(x.verifiedExtras||[])]:[];
  const ref=ft?(g&&[g.spHome,g.spDraw,g.spAway].every(validSP)?{had:[g.spHome,g.spDraw,g.spAway]}:null):
    g&&validSP(g.spHome)&&validSP(g.spAway)&&g.sharpTotLine>0&&Number.isFinite(g.sharpHdcLine)&&g.sharpHdcLine!==0?
    {home:g.spHome,away:g.spAway,total:g.sharpTotLine,line:g.sharpHdcLine}:null;
  return {home:team(h),away:team(a),verified,ref,issue,history,formScale,gates:v.dynamicGates,eventId:g?.eventId||''};
}
function evaluate(x,games,board,v,now,profile,replay=null){
  const gamesFor=games.filter(g=>['sport','matchYmd','homeKey','awayKey'].every(k=>g[k]===x[k]));
  const listed=board.filter(b=>['sport','saleYmd','code'].every(k=>b[k]===x[k]));
  const g=gamesFor.length===1?gamesFor[0]:null;
  const inputs=context(x,g,v,listed.length===1?listed[0]:null,profile,now,!!replay);
  // Archive-only simulations never enter the feed or authorize a phone ticket.
  const studyPools=replay?.study?replay.pools:null;
  const ft=x.sport==='FTB';
  const m=ft?{homeName:x.home,awayName:x.away}:{home:x.homeKey,away:x.awayKey};
  applyQuote(m,x,inputs);
  if(replay)confirmedMarkets.set(m,{engine:true,archived:true,studyPools,now,snapshot:marketValues(m)});
  const audit={version:1,inputs,stamp:quoteFacts(x),score:[],pick:'',reason:dataIssue(m,ft,now)};
  if(audit.reason)return audit;
  confirmedMarkets.set(m,{engine:true,archived:!!replay,studyPools,now,snapshot:marketValues(m)});
  const model=ft?computeFootballPickSummary(m):computeMatchQuant(m);
  const best=ft?model.best:model.bestPrimary;
  audit.score=model.projection;
  audit.reason=best.reason;
  audit.bestEV=best.ev;
  audit.requiredEV=best.gate;
  if(replay){
    audit.outcome=ft?[model.fH,model.fD,model.fA]:[model.homeWinProb,model.awayWinProb];
    audit.marketProbabilities=(ft?model.cands:model.candidates).filter(c=>c.quoted)
      .map(c=>[c.code,c.rawProb,scoreRule(c.code,m)]);
  }
  if(best.passes)Object.assign(audit,{pick:best.code,rule:scoreRule(best.code,m),sp:best.sp,prob:best.prob,
    ev:best.ev,bucket:best.bucket,gate:best.gate,label:best.label,pool:best.pool});
  return audit;
}
if(require.main===module){
  const {quotes,games,board,vault,now,profiles}=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
  process.stdout.write(JSON.stringify(quotes.map((x,i)=>evaluate(x,games,board,vault,now,profiles?.[i]))));
}
module.exports={scoreDistribution,evaluate,grade,scoreRule,decide,marketValues,confirmedMarkets,applyQuote,computeFootballPickSummary};
