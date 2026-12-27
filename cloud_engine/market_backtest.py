"""Rolling, one-unit paper evaluation. Prices from the future are never model inputs."""
import argparse
from collections import Counter,defaultdict
from datetime import date,datetime,time,timedelta
from math import isfinite
from statistics import median
import json
import subprocess

from cloud_realtime_sniper import CN,ROOT,evolve,calibrate,settle
from form import FormBook
from history_store import STORE,SOURCES,read,save,index_games,collect,load
from observations import stats
import settlements
from replay_policy import MODEL,SCALES,choose

PRICE_FIELDS=('sport','code','time','saleYmd','matchYmd','saleEnd','home','away','league','quoteSource',
              'verifiedBy','verifiedPools','pools','singles','spH','spD','spA','spHhad','rqLine',
              'spHome','spAway','spHdcHome','spHdcAway','spHdcLine','spOver','spUnder','spTotLine')
GAME_FIELDS=('sport','time','matchYmd','league','eventId','homeKey','awayKey','seasonType')
REF_FIELDS=('spHome','spDraw','spAway','sharpHdcLine','sharpTotLine')
RATINGS=('ftbEloOffsets','teamEloOffsets','ftbRatings','bktRatings')
SPORTS={'FTB':'足球','BKT':'篮球'}


def fields(row,keys):
    return {k:row[k] for k in keys if k in row}


def before_close(x):
    try:
        cut=datetime.fromisoformat(x['saleEnd'])
        ko=datetime.fromisoformat(x['matchYmd']+'T'+x['time'][-5:]).replace(tzinfo=CN)
        if x.get('observed'):
            return datetime.fromisoformat(x['fetchedAt'])<cut<=ko
        keys=SOURCES[x['sport']]
        times=([x['hadAt'],x['hHadAt']] if x['sport']=='FTB' else [x['quoteTimes'][k] for k in keys])
        day=date.fromisoformat(x['saleYmd'])
        return (day<=cut.astimezone(CN).date() and cut<=ko and
                all(ko-timedelta(days=7)<=datetime.fromisoformat(t)<cut for t in times))
    except (ValueError,TypeError,KeyError):
        return False


def category(x,g,ref):
    needed=set(SOURCES[x['sport']])
    if not g:
        return '赛事或赛果未匹配'
    if x.get('conflict'):
        return '报价或赛事冲突'
    if not needed.issubset(x.get('pools',[])):
        return '缺主玩法'
    if not ref:
        return '缺独立开盘'
    if before_close(x):
        if x.get('observed') and x['quoteSource']=='中国体彩':
            return 'strict'
        if x.get('verifiedBy') and x['verifiedBy']!=x['quoteSource'] and needed.issubset(x['verifiedPools']):
            return 'strict'
        return 'single'
    if x['sport']=='BKT' and not x.get('quoteTime') and not x.get('timestamped'):
        return 'untimed'
    return '时间不合格'


def as_of(x,g,ref,book,day):
    """An allowlist here prevents sh, sa, payouts, closing and post-game state leaking."""
    price=fields(x,PRICE_FIELDS)
    if x.get('observed'):
        price.update(fields(x,('verifiedExtras','otherSP','fetchedAt','expiresAt')))
    price.update(homeKey=g['homeKey'],awayKey=g['awayKey'])
    game={**fields(g,GAME_FIELDS),**fields(ref,REF_FIELDS)}
    fixture={**fields(game,GAME_FIELDS),'saleYmd':x['saleYmd'],'code':x['code'],'state':'priced'}
    form=book.profile(g['sport'],g['league'],g['homeKey'],g['awayKey'],day)
    form.update(eventId=g['eventId'])
    return dict(quote=price,game=game,history=form,listing=fixture,pools=price['pools'])


def implied(odds):
    if not all(isinstance(o,(int,float)) and isfinite(o) and o>1 for o in odds):
        return None
    rate=1/sum(1/o for o in odds)
    return rate,[rate/o for o in odds]


def payout_prices(probabilities,retention):
    """Power transform preserves rank and keeps even a strong favourite above one."""
    if not 1/len(probabilities)<retention<1 or not all(0<p<1 for p in probabilities):
        return
    lo,hi=0.,1.
    for _ in range(55):
        k=(lo+hi)/2
        if sum(p**k for p in probabilities)>1/retention:
            lo=k
        else:
            hi=k
    values=[round(p**(-hi),5) for p in probabilities]
    return values if min(values)>1 else None


def reference_gap(x,g,ref,prior):
    """Descriptive only, never merged with the historical SP table or a live quote."""
    if not ref or not g or x.get('conflict') or len(prior)<10:
        return
    ft=x['sport']=='FTB'
    if ('HAD' if ft else 'MNL') in x['pools']:
        return
    order=('spHome','spDraw','spAway') if ft else ('spHome','spAway')
    fair=implied([ref[k] for k in order])
    if not fair:
        return
    rate=median(prior)
    aligned=payout_prices(fair[1],rate)
    if not aligned:
        return
    return dict(eventId=g['eventId'],sport=x['sport'],saleYmd=x['saleYmd'],code=x['code'],
                referenceOnly=True,priorCount=len(prior),payout=round(rate,6),
                fair=[round(p,6) for p in fair[1]],indicative=aligned)


def result(x,g,a,tier):
    row=dict(date=x['saleYmd'],sport=x['sport'],eventId=g['eventId'],code=x['code'],home=x['home'],away=x['away'],tier=tier,
             reason=a['reason'],score=a['score'],observed=bool(x.get('observed')))
    if 'outcome' not in a:
        return row
    y=(0 if g['sh']>g['sa'] else 1 if g['sh']==g['sa'] else len(a['outcome'])-1)
    ps=a['outcome']
    if abs(sum(ps)-1)>1e-5 or not all(0<=p<=1 for p in ps):
        raise ValueError('Invalid score distribution')
    row.update(brier=sum((p-int(j==y))**2 for j,p in enumerate(ps)),correct=ps.index(max(ps))==y)
    if a['pick']:
        if a['reason'] or a['ev']<a['gate'] or a['sp']<=1:
            raise ValueError('Invalid archived recommendation')
        row.update(a['rule'],status='pending',market=a['pick'],sp=a['sp'],bucket=a['bucket'],
                   predProb=round(a['prob'],5),ev=round(a['ev'],5),gate=a['gate'],
                   singleConfirmed=a['pick'].split('_')[0] in x.get('singles',[]))
        if not settle(row,g,g['matchYmd']):
            raise ValueError('Ungradable archived pick')
    return row


def metrics(rows):
    evaluated=[r for r in rows if 'brier' in r]
    n=len(evaluated)
    picks=[r for r in rows if r.get('market')]
    return dict(**stats(picks),eligible=len(rows),evaluated=n,
                observed=sum(r['observed'] for r in rows),brier=round(sum(r['brier'] for r in evaluated)/n,7) if n else None,
                accuracy=round(sum(r['correct'] for r in evaluated)/n,6) if n else None,
                singleConfirmed=sum(r['singleConfirmed'] for r in picks))


def run_batch(worker,payload):
    worker.stdin.write(json.dumps(payload,allow_nan=False,separators=(',',':'))+'\n')
    worker.stdin.flush()
    return json.loads(worker.stdout.readline())


def replay(end,rows,refs,finals,worker):
    by_day=defaultdict(list)
    counts={s:Counter() for s in SOURCES}
    seen=Counter(g['eventId'] for _,g in rows if g)
    for x,g in rows:
        ref=x.get('observedRef') or (refs.get(g['eventId'],{}).get('open') if g else None)
        tier='重复赛事' if g and seen[g['eventId']]>1 else category(x,g,ref)
        by_day[date.fromisoformat(x['saleYmd'])].append((x,g,ref,tier))
        counts[x['sport']][tier]+=1
    book=FormBook()
    previous=defaultdict(list)
    ratings={}
    pos=0
    trials={scale:[] for scale in SCALES}
    study=[]
    gaps=[]
    for day,items in sorted(by_day.items()):
        # Drop all games from the same Beijing day, including the overnight NBA slate.
        while pos<len(finals) and finals[pos][2]<day:
            r=finals[pos]
            book.add(r)
            sp,league,ymd,h,a,sh,sa=r
            evolve(ratings,dict(sport=sp,eventId=str(pos),completed=True,homeKey=h,awayKey=a,sh=sh,sa=sa))
            pos+=1
        cases=[]
        targets=[]
        strict=[]
        for x,g,ref,tier in items:
            if tier=='缺主玩法':
                adjusted=reference_gap(x,g,ref,previous[x['sport']])
                if adjusted:
                    gaps.append(adjusted)
            if tier not in ('strict','untimed','single'):
                continue
            if tier=='strict':
                strict.append(len(cases))
            cases.append(as_of(x,g,ref,book,day))
            targets.append((x,g,tier))
        for x,g,ref,tier in items:
            if not g or x.get('conflict'):
                continue
            names=('spH','spD','spA') if x['sport']=='FTB' else ('spHome','spAway')
            market=implied([x.get(k) for k in names])
            if market and .5<market[0]<1:
                previous[x['sport']].append(market[0])
        if not cases:
            continue
        groups=[]
        sinks=[]
        for scale,sink in [*trials.items(),(1.,study)]:
            # A next-day game must finish before its outcome can change gates.
            prior=[p for p in reversed(sink) if p.get('settledDate','9999')<str(day)]
            groups.append(dict(indices=list(range(len(cases))) if sink is study else strict,
                               scale=scale,study=sink is study,gates=calibrate(prior)))
            sinks.append(sink)
        now=int(datetime.combine(day,time(12),tzinfo=CN).timestamp()*1000)
        answers=run_batch(worker,dict(cases=cases,groups=groups,ratings=fields(ratings,RATINGS),now=now))
        for group,answer,sink in zip(groups,answers,sinks,strict=True):
            for i,a in zip(group['indices'],answer,strict=True):
                x,g,tier=targets[i]
                sink.append(result(x,g,a,tier))
    return counts,trials,study,gaps


def report(end,days,counts,trials,study,gaps,missing):
    split1=str(end-timedelta(days=30))
    split2=str(end-timedelta(days=15))
    policy=dict(model=MODEL,asOf=str(end))
    doc=dict(start=str(end-timedelta(days=days)),through=str(end-timedelta(days=1)),
             validation=split1,holdout=split2,coverage=counts,missingDays=missing,
             method='每条按 1 单位模拟。仅双源、赛前时间合格、独立开盘齐全的主要玩法参与参数验证。参考估值永不计入。',
             strict={},sensitivity={},alignedReferences=len(gaps),decisions=[])
    for sp in SOURCES:
        parts={}
        for scale,rows in trials.items():
            selected=[r for r in rows if r['sport']==sp]
            parts[scale]=dict(train=metrics([r for r in selected if r['date']<split1]),
                              validation=metrics([r for r in selected if split1<=r['date']<split2]),
                              test=metrics([r for r in selected if r['date']>=split2]))
        chosen,why=choose(parts)
        policy[sp]=dict(selected=chosen,why=why,segments=parts)
        base=[r for r in trials[1.] if r['sport']==sp]
        doc['strict'][sp]=dict(**metrics(base),watch=Counter(r['reason'] for r in base if not r.get('market')),
                               selected=chosen,reason=why)
        doc['sensitivity'][sp]=metrics([r for r in study if r['sport']==sp])
        for r in base:
            if r.get('market'):
                doc['decisions'].append(fields(r,('sport','eventId','date','code','home','away','market','score','line','sp',
                                                  'status','finalScore','predProb','ev','gate','singleConfirmed','observed')))
    doc['strict']['all']=metrics(trials[1.])
    return doc,policy


def write_summary(doc):
    def pct(v):
        return '—' if v is None else f'{v:.2%}'
    lines=['# 赛前赔率与模型回测','',f"北京时间销售日 {doc['start']} 至 {doc['through']}。末 30 天依次分为 15 天验证、15 天留出。",'',
           '## 赛前变价可追溯，两个公开来源相符','',
           '|项目|符合价格条件|完成计算|命中 / 推荐|命中率|模拟 ROI|胜负方向准确率|Brier 误差|',
           '|---|---:|---:|---:|---:|---:|---:|---:|']
    for sp,label in {**SPORTS,'all':'合计'}.items():
        r=doc['strict'][sp]
        lines.append(f"|{label}|{r['eligible']}|{r['evaluated']}|{r['won']} / {r['settled']}|{pct(r['hitRate'])}|{pct(r['roi'])}|{pct(r['accuracy'])}|{r['brier'] if r['brier'] is not None else '—'}|")
    lines+=['','胜负方向准确率统计所有可计算场次，推荐命中率只统计过风控的玩法。无结算时不报收益率。','',
            '同一份云端模型逐日重建近期战绩、交锋、实力、动态阈值。只加入销售日之前的完赛记录。赛果在模型返回后另行计算。表内为默认参数，未将筛选出的新参数倒用于历史业绩。','',
            '优先采用云端在销售日实际记录的第一份合格快照，其余历史竞彩来自 500 彩票网变价页和彩票宝，对照 ESPN 赛程与赛果。只取可追溯至停售前的足球胜平负与让球、NBA 胜负与让分及大小分。无变价时间的胜分差不参与。历史补录的独立参考只用 ESPN 开盘，无法证明与竞彩每一刻同步。','',
            '每个方向等额 1 单位，命中计 SP 减 1，未中计 −1。并非每个玩法都支持单关，这些数字不能当作实际可成交的收益或收益承诺。','',
            '## 筛选和参数保护','']
    for sp,label in SPORTS.items():
        r=doc['strict'][sp]
        c=doc['coverage'][sp]
        lines.append(f"- {label}归档 {sum(c.values())} 场。近期状态权重 {r['selected']:g} 倍。{r['reason']}。")
    lines+=['',f"缺失日期与项目组合共 {len(doc['missingDays'])} 个。另有 {doc['alignedReferences']} 条仅供比较的去水换算，未参与推荐、回测或调参。单源和无时间收盘价仅在 sensitivity 字段独立试算。",'',
            '[逐场结果与剔除原因](docs/history_report.json) · [训练、验证、留出分段](cloud_engine/history/policy.json) · [原始归档](cloud_engine/history/days) · [赛前记录](cloud_engine/observed)']
    book=doc['results']['counts']
    lines+=['',f"全部项目另有[公开赛果表](cloud_engine/history/settlements)，覆盖足球 {book['FTB']} 场、篮球 {book['BKT']} 场，含已纳入回测的赛事。只有赛果或没有完整模型的联赛不会产生历史推荐。"]
    lines+=['','## 逐场核分','',
            '足球按主队、客队排列，篮球按客队、主队排列。让球和让分的正负号都对应主队。','',
            '|销售日|对阵|玩法|SP|预测|完场|核分|','|---|---|---|---:|---:|---:|---|']
    for r in sorted(doc['decisions'],key=lambda d:(d['date'],d['code']),reverse=True):
        a,b=(r['home'],r['away']) if r['sport']=='FTB' else (r['away'],r['home'])
        market,side=r['market'].split('_',1)
        line=r['line']
        text={'HAD':'胜平负','HHAD':f'让球 {line:+g}','MNL':'胜负','HDC':f'让分 {line:+g}',
              'HILO':f'总分 {line:g}','WNM':'胜分差'}[market]
        label={'H':'主胜','A':'客胜','D':'平','U':'小','O':'大'}.get(side,side)
        score=':'.join(map(str,r['score']))
        status='命中' if r['status']=='won' else '未中'
        lines.append(f"|{r['date']} {r['code']}|{a} · {b}|{text} {label}|{r['sp']:.2f}|{score}|{r['finalScore']}|{status}|")
    lines+=['',f"以上 {len(doc['decisions'])} 条回放中，有 {doc['strict']['all']['singleConfirmed']} 条能核实可单关。其余只用于按方向比较模型。",
            '','## 放宽历史取价证明后的对照','',
            '以下试算还包括单源或无变价时刻的价格，不能证实当时可按该价买到。它们独立计算，不进入七天留单和参数选择。','']
    for sp,label in SPORTS.items():
        r=doc['sensitivity'][sp]
        lines.append(f"- {label}在 {r['evaluated']} 场中模拟选择 {r['settled']} 场，命中 {r['won']} 场，命中率 {pct(r['hitRate'])}，模拟 ROI {pct(r['roi'])}。")
    (ROOT/'HISTORY_REPORT.md').write_bytes(('\n'.join(lines)+'\n').encode())


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--refresh',action='store_true')
    parser.add_argument('--end',type=date.fromisoformat,default=datetime.now(CN).date()-timedelta(days=1))
    args=parser.parse_args()
    end=args.end
    days=90
    if end>=datetime.now(CN).date():
        raise ValueError('Only completed sales days')
    if args.refresh:
        collect(end,days,8)
        settlements.refresh(end,days)
    finals,index=index_games()
    rows,refs,missing=load(end,days,index,args.refresh)
    if not rows or not finals:
        raise RuntimeError('Data missing, retaining previous report')
    with subprocess.Popen(['node',str(STORE.parent/'roll_day.cjs')],text=True,encoding='utf8',
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE) as worker:
        try:
            counts,trials,study,gaps=replay(end,rows,refs,finals,worker)
        finally:
            worker.stdin.close()
        if worker.wait(timeout=10):
            raise RuntimeError('Incomplete replay')
    doc,policy=report(end,days,counts,trials,study,gaps,missing)
    doc['results'],links=settlements.summary(end,days)
    save(STORE/'settled_quotes.json',links)
    save(STORE/'policy.json',policy)
    save(STORE/'reference_only.json',dict(method='ESPN open, proportional de-vig, power transform to previous same-pool median payout',rows=gaps))
    save(ROOT/'docs/history_report.json',doc)
    write_summary(doc)
    print('Archive',len(rows),'missing date/sport',len(missing),'reference only',len(gaps))
    for sp in SPORTS:
        print(sp,'strict',doc['strict'][sp],'sensitivity',doc['sensitivity'][sp])


if __name__=='__main__':
    main()
