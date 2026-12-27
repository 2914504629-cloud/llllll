"""Pure GitHub Actions data collector. No web server, model service or user ledger."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import math
import subprocess
import os
import re
import unicodedata
import requests
from odds import resolve
from fixture_board import collect_board, reconcile_board
from form import build_profiles
from league_form import add_league_form

ROOT = Path(__file__).resolve().parents[1]
VAULT = ROOT / 'cloud_engine/memory_vault.json'
FEED = ROOT / 'docs/daily_live_feed.json'
CN = timezone(timedelta(hours=8))
BASE = 'https://site.api.espn.com/apis/site/v2/sports/'
LEAGUES = {'basketball/nba':'NBA', 'soccer/eng.1':'英超', 'soccer/esp.1':'西甲',
           'soccer/ger.1':'德甲', 'soccer/ita.1':'意甲', 'soccer/fra.1':'法甲',
           'soccer/aus.1':'澳超','soccer/por.1':'葡超'}
SPORTTERY = 'https://webapi.sporttery.cn/gateway/'
OFFICIAL = {
    'basketball':'jc/basketball/getMatchListV1.qry?clientCode=3001',
    'football':'uniform/football/getMatchCalculatorV1.qry?poolCode=hhad,had&channel=c',
}
MARKETS = {'bkt_ml':'篮彩胜负','bkt_hdc':'篮彩让分','ftb_had':'足彩胜平负','ftb_hhad':'足彩让球'}
TEAMS = json.loads((ROOT/'cloud_engine/team_aliases.json').read_text('utf-8'))


def norm(name):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(name or '')) if c.isalnum()).upper()


ALIASES = {s:{norm(alias):k for k,v in d.items() for alias in [k,*v]} for s,d in TEAMS.items()}


def canon_team(name, sport='BKT'):
    return ALIASES[sport].get(norm(name), norm(name))


def team_key(team, sport):
    for field in ['displayName','shortDisplayName','name','abbreviation']:
        k = ALIASES[sport].get(norm(team.get(field)))
        if k:
            return k
    return norm(team.get('displayName') or team.get('abbreviation'))


def get(url):
    try:
        r = requests.get(url, timeout=(5, 12))
        if r.status_code != 200:
            return 'HTTP '+str(r.status_code), {}
        data = r.json()
        return ('ok', data) if isinstance(data, dict) else ('bad response', {})
    except (ValueError, requests.RequestException) as error:
        return type(error).__name__, {}


def num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else 0
    except (ValueError, TypeError):
        return 0


def price(odds, pool, side):
    a = num((((odds.get(pool) or {}).get(side) or {}).get('close') or {}).get('odds'))
    return round(1+(a/100 if a>0 else -100/a), 4) if abs(a)>=100 else 0


def scoreboard(events, league):
    sp = 'BKT' if league=='NBA' else 'FTB'
    for e in events:
        try:
            stamp = datetime.fromisoformat(e['date']).astimezone(CN)
            comp = e['competitions'][0]
            st = (comp.get('status') or e['status'])['type']
            pair = {x['homeAway']:x for x in comp['competitors']}
            a,h = pair['away'],pair['home']
            ak,hk = team_key(a['team'],sp),team_key(h['team'],sp)
            if not (ak and hk) or ak==hk:
                continue
            sa,sh = a.get('score'),h.get('score')
            # Only explicit league FT, never penalties, AET, postponements or live scores.
            ok = st.get('completed') is True and st['state']=='post' and (
                st['name']=='STATUS_FINAL' if sp=='BKT' else st['name'] in ('STATUS_FULL_TIME','STATUS_FINAL'))
            if ok and (not str(sa).isdigit() or not str(sh).isdigit() or sp=='BKT' and (int(sa)==int(sh) or min(int(sa),int(sh))<1)):
                continue
            odds = (comp.get('odds') or [None])[0] or {}
            yield dict(eventId=('NBA_' if sp=='BKT' else 'FTB_')+str(e['id']), sport=sp,
                       matchYmd=stamp.date().isoformat(), time=stamp.strftime('%m-%d %H:%M'), league=league,
                       homeKey=hk,awayKey=ak,home=TEAMS[sp].get(hk,[h['team']['displayName']])[0],
                       away=TEAMS[sp].get(ak,[a['team']['displayName']])[0],sh=int(num(sh)),sa=int(num(sa)),
                       **({'seasonType':(e.get('season') or {}).get('type')} if sp=='BKT' else
                          {'spDraw':price(odds,'moneyline','draw')} if st['state']=='pre' else {}),
                       phase=st['state'],completed=ok,spHome=price(odds,'moneyline','home'),
                       spAway=price(odds,'moneyline','away'),sharpTotLine=num(odds.get('overUnder')),
                       sharpHdcLine=num(odds.get('spread')))
        except (KeyError, TypeError, ValueError, IndexError, AttributeError):
            continue


def parse_official(payload, sp):
    groups = (payload.get('value') or {}).get('matchInfoList')
    if not isinstance(groups,list):
        raise ValueError('Missing match groups')
    for group in groups:
        for x in group.get('subMatchList',[]):
            had,hh,mnl,hdc,tot = [x.get(k) or {} for k in ('had','hhad','mnl','hdc','hilo')]
            home,away = x.get('homeTeamAbbName'),x.get('awayTeamAbbName')
            day = str(x.get('matchDate') or group.get('matchDate') or '')[:10]
            code = x.get('matchNumStr')
            if not (home and away and code and re.fullmatch(r'\d{4}-\d{2}-\d{2}',day)):
                continue
            singles = []
            for p in x.get('poolList') or []:
                if str(p.get('single') or p.get('singleStatus'))=='1':
                    singles.append(str(p.get('poolCode','')).upper())
            yield dict(sport=sp,code=code,home=home,away=away,homeKey=canon_team(home,sp),
                       awayKey=canon_team(away,sp),matchYmd=day,time=day[5:]+' '+str(x.get('matchTime') or '')[:5],
                       officialId=str(x.get('matchId') or code),league=x.get('leagueAbbName') or '体彩',
                       closed=str(x.get('sellStatus', '')).upper() in ('0','CLOSED','STOP','SUSPENDED'),
                       endTime=x.get('sellEndTime') or '', singles=singles,
                       spH=num(had.get('h')),spD=num(had.get('d')),spA=num(had.get('a')),
                       spHhad=[num(hh.get(k)) for k in 'hda'],rqLine=num(hh.get('goalLine')),
                       spAway=num(mnl.get('a')),spHome=num(mnl.get('h')),spHdcLine=num(hdc.get('goalLine')),
                       spHdcHome=num(hdc.get('h')),spHdcAway=num(hdc.get('a')),spTotLine=num(tot.get('goalLine')),
                       spOver=num(tot.get('h')),spUnder=num(tot.get('l')))


def evolve(v, g):
    ft = g['sport']=='FTB'
    ids = v.setdefault('ftbLearnedIds' if ft else 'learnedIds',{})
    key = g['eventId']
    if not g['completed'] or key in ids:
        return False
    ids[key] = True
    xp = 'ftbXpCount' if ft else 'xpCount'
    v[xp] = v.get(xp,0)+1
    elo = v.setdefault('ftbEloOffsets' if ft else 'teamEloOffsets',{})
    ratings = v.setdefault('ftbRatings' if ft else 'bktRatings',{})
    a,h = g['awayKey'],g['homeKey']
    diff = g['sh']-g['sa']
    w = .35 if not ft and abs(diff)>=22 else 1.
    exp = 1/(1+10**((elo.get(a,0)-elo.get(h,0)-(48 if ft else 55))/400))
    delta = 16*w*((1 if diff>0 else 0 if diff<0 else .5)-exp)
    elo[h],elo[a] = round(elo.get(h,0)+delta,3),round(elo.get(a,0)-delta,3)
    for t,opp,sc,base in [(h,a,g['sh'],1.49 if ft else 114),(a,h,g['sa'],1.18 if ft else 112)]:
        off = ratings.setdefault(t,dict(off=0.,defense=0.))
        defense = ratings.setdefault(opp,dict(off=0.,defense=0.))
        err = sc-base-off['off']-defense['defense']
        update = w*.04*min(2 if ft else 24,max(-2 if ft else -24,err))
        off['off'] = round(off['off']+update,4)
        defense['defense'] = round(defense['defense']+update,4)
    return True


def same(a,b):
    if a.get('eventId'):
        return a['eventId']==b.get('eventId') and a['sport']==b['sport']
    return all(a.get(k) and a[k]==b.get(k) for k in ('sport','matchYmd','homeKey','awayKey'))


def calibrate(journal):
    out = {}
    for k,name in MARKETS.items():
        rows = [p for p in journal if p.get('bucket')==k and p.get('status') in ('won','lost')]
        rows.sort(key=lambda p:p.get('settledDate',''),reverse=True)
        n = len(rows)
        pred = sum(p['predProb'] for p in rows)/max(n,1)
        hit = sum(p['status']=='won' for p in rows)/max(n,1)
        streak = next((i for i,p in enumerate(rows) if p['status']=='won'),n)
        gate = .085 if streak>=3 or n>=5 and pred-hit>.15 else .06 if streak>=2 or n>=3 and pred-hit>.08 else .045
        out[k] = dict(name=name,sampleN=n,predAvg=pred,actualHit=hit,streakLoss=streak,currentGate=gate,
                      confMult=.90 if gate>.06 else .94 if gate>.045 else 1.,status='收紧' if gate>.045 else '基准')
    return out


def settle(p,g,stamp):
    if p.get('status')!='pending' or not g['completed'] or not same(p,g):
        return False
    ft = g['sport']=='FTB'
    d = g['sh']-g['sa']
    adj = d+p['line']
    kind=p.get('ruleKind')
    if kind=='BKT_TOT':
        adj=g['sh']+g['sa']-p['line']
    if kind=='BKT_WNM':
        adj=d
    if not ft and not adj:
        return False
    won = p['pickSide']==('home' if adj>0 else 'away' if adj<0 else 'draw')
    if kind=='BKT_TOT':
        won=p['pickSide']==('over' if adj>0 else 'under')
    if kind=='BKT_WNM':
        lo,hi=map(int,p['margin'][1:].replace('26P','26_999').split('_'))
        won=won and lo<=abs(d)<=hi
    blocked = kind!='BKT_TOT' and p['line'] and (p['pickSide']=='home' and d>0 or p['pickSide']=='away' and d<0)
    title = '正向命中验证' if won else '赢球但未过让步' if blocked else (
        '一球之差' if ft else '单球权之差') if abs(adj)<=(1 if ft else 3) else '大比分方向偏差'
    score = f"{g['sh']}:{g['sa']}" if ft else f"{g['sa']}:{g['sh']}"
    p.update(status='won' if won else 'lost',eventId=g['eventId'],settledDate=stamp,finalScore=score,
             reflectionTitle=title,reflectionText=f"{title}，完场 {score}，按赛前盘口 {p['line']:+g} 核分。"
             +('保持平注，单场结果无法验证长期胜率。' if won else '复核让步、阵容与赛前估计，避免追补。'),
             evolutionApplied='独立经验库已核对'+(' · 0.35× 降噪' if not ft and abs(d)>=22 else ''))
    return True


def evaluate_quotes(quotes, games, board, vault, now, profiles=None):
    """Run the exact same decision engine as each standalone page, once per feed."""
    keys=('ftbEloOffsets','teamEloOffsets','ftbRatings','bktRatings','dynamicGates','validatedScales')
    data=dict(quotes=quotes,games=list(games),board=board,vault={k:vault.get(k,{}) for k in keys},
              profiles=profiles,now=int(now.timestamp()*1000))
    result=subprocess.run(['node',str(ROOT/'cloud_engine/decision.cjs')],
                          input=json.dumps(data,allow_nan=False),text=True,encoding='utf8',
                          capture_output=True,check=True,timeout=25,
                          env={k:os.environ[k] for k in ('PATH','Path','SystemRoot') if k in os.environ})
    decisions=json.loads(result.stdout)
    if not isinstance(decisions,list) or len(decisions)!=len(quotes):
        raise ValueError('Incomplete decision batch')
    for x,audit in zip(quotes,decisions):
        x['analysis']=audit
        print('Decision',x['code'],audit['pick'] or 'WATCH',audit['reason'])


def predictions(x, g, vault, now):
    """Only the single model-approved direction may enter the public journal."""
    q=x.get('analysis') or {}
    if (not q.get('pick') or q.get('reason') or q.get('version')!=1 or x.get('closed') or
        x.get('conflict') or not g or g['phase']!='pre' or g.get('completed') or not same(x,g)
        or g['time']!=x['time'] or q['inputs']['eventId']!=g['eventId']
        or g['matchYmd']+' '+g['time'][-5:]<=now[:16]):
        return
    dt=datetime.fromisoformat(now).replace(tzinfo=CN)
    if not all(datetime.fromisoformat(x[k])>dt for k in ('saleEnd','expiresAt')):
        return
    r=q['rule']
    side,line=r['pickSide'],r['line']
    ft=x['sport']=='FTB'
    if (q['ev']<max(.045,q['gate']) or q['sp']<=1 or r['sport']!=x['sport']
            or q['prob']-1/q['sp']<.025):
        return
    # Independently apply the same settlement rule to the projected score.
    score=q.get('score')
    if not isinstance(score,list) or len(score)!=2 or not all(type(n) is int and n>=0 for n in score):
        return
    sh,sa=score if ft else reversed(score)
    if not ft and (sh==sa or min(sh,sa)<1):
        return
    check=dict(r,status='pending',eventId=g['eventId'])
    if not settle(check,dict(g,completed=True,sh=sh,sa=sa),now) or check['status']!='won':
        return
    yield dict(id=f"C_{g['eventId']}_{q['pick']}_{line}",sport=x['sport'],eventId=g['eventId'],
               lockedDate=now,matchYmd=x['matchYmd'],homeKey=x['homeKey'],awayKey=x['awayKey'],
               code=x['code'],league=x['league'],leftTeam=x['home'] if ft else x['away'],
               rightTeam=x['away'] if ft else x['home'],quoteSource=x['quoteSource'],saleYmd=x['saleYmd'],
               bucket=q['bucket'],pickSide=side,line=line,ruleKind=r['ruleKind'],margin=r['margin'],
               status='pending',sp=q['sp'],market=q['pick'],projection=q['score'],predProb=round(q['prob'],5),
               evAtLock=round(q['ev'],5),shopWords=x['code']+' '+q['pool']+' '+q['label'])


def push(title,body):
    topic,token,key = [os.getenv(k) for k in ('NTFY_TOPIC','PUSHPLUS_TOKEN','BARK_KEY')]
    jobs=[]
    if topic:
        jobs.append(('ntfy','https://ntfy.sh/',dict(topic=topic,title=title,message=body)))
    if token:
        jobs.append(('PushPlus','https://www.pushplus.plus/send',dict(token=token,title=title,content=body)))
    if key:
        jobs.append(('Bark','https://api.day.app/push',dict(device_key=key,title=title,body=body,sound='calypso')))
    for channel,url,payload in jobs:
        try:
            r=requests.post(url,json=payload,timeout=10)
            r.raise_for_status()
            if channel!='ntfy' and str(r.json().get('code'))!='200':
                raise ValueError()
            print(channel,'accepted')
        except (requests.RequestException,ValueError):
            print(channel,'delivery failed')


def collect_odds(now, fixture_job=None):
    def read(name):
        sp='FTB' if name=='football' else 'BKT'
        status,payload=get(SPORTTERY+OFFICIAL[name])
        rows=[]
        if status=='ok':
            try:
                rows=list(parse_official(payload,sp))
            except (TypeError,KeyError,IndexError,ValueError,AttributeError):
                status='bad payload'
        expected=set()
        if rows and fixture_job is not None:
            for (sport,_),(state,listing) in fixture_job.result().items():
                if sport==sp and state=='ok':
                    expected.update((g['saleYmd'],g['code']) for g in listing if g['scheduled']
                                    and g['matchYmd']+' '+g['time'][-5:]>now.strftime('%Y-%m-%d %H:%M'))
        return resolve(sp,rows,status,now,canon_team,expected)

    prices,details,health={},{},{}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for name,(rows,info) in zip(OFFICIAL,pool.map(read,OFFICIAL)):
            prices[name]=rows
            details[name]=info
            health[name+'Official']=info['primary']
            health[name]='ok' if rows else 'no valid quotes'
    return prices,details,health


def snapshot_age(feed,now):
    try:
        age=(now-datetime.fromisoformat(feed['updated_at'])).total_seconds()
        if age >= 0:
            return age
    except (ValueError,TypeError,KeyError):
        pass
    return float('inf')


def same_odds(feed,prices,details):
    def strip_times(rows):
        return [{k:v for k,v in r.items() if k not in ('fetchedAt','expiresAt','analysis')} for r in rows]
    return details==feed.get('oddsSources') and all(
        strip_times(prices[k])==strip_times(feed.get('sporttery'+k.title(),[])) for k in OFFICIAL)


def still_current(feed,now):
    for sport in OFFICIAL:
        rows=feed.get('sporttery'+sport.title())
        if not rows or feed.get('sources',{}).get(sport)!='ok':
            return False
        for row in rows:
            if row['matchYmd']+' '+row['time'][-5:]<=now.strftime('%Y-%m-%d %H:%M'):
                return False
            if not row.get('closed') and row.get('saleEnd','')<=now.isoformat():
                return False
    return True


def main(check_odds=False):
    v=json.loads(VAULT.read_text('utf-8'))
    now=datetime.now(CN)
    if check_odds:
        previous=json.loads(FEED.read_text('utf-8')) if FEED.exists() else {}
        age=snapshot_age(previous,now)
        same_day=previous.get('marketDay')==now.date().isoformat() and previous.get("decisionVersion")==2
        if age<300 and same_day and still_current(previous,now):
            print('SP check skipped: healthy snapshot less than five minutes old.')
            return
    with ThreadPoolExecutor(max_workers=2) as tasks:
        fixture_job=tasks.submit(collect_board,now,canon_team)
        prices,odds_sources,health=collect_odds(now,fixture_job)
        schedule=reconcile_board(fixture_job.result(),prices,odds_sources,now)
    if check_odds:
        if age<1200 and same_day and previous.get('marketSchedule')==schedule and same_odds(previous,prices,odds_sources):
            print('SP unchanged: retaining the original timestamp and skipping publication.')
            return
        print('SP changed or full refresh overdue. Publishing one consistent snapshot.')
    stamp=now.strftime('%Y-%m-%d %H:%M:%S')
    v['updated_at']=now.astimezone(timezone.utc).isoformat()
    journal=v.setdefault('predictionJournal',[])
    dates={(now+timedelta(days=n)).strftime('%Y%m%d') for n in (-2,-1,0,1)}
    # ESPN may group a Beijing overnight fixture under the preceding local date.
    for rows in prices.values():
        for x in rows:
            kickoff=datetime.fromisoformat(x['matchYmd']).date()
            if 0<=(kickoff-now.date()).days<=5:
                dates.update((kickoff-timedelta(days=i)).strftime('%Y%m%d') for i in (0,1))
    older=sorted({p['matchYmd'].replace('-','') for p in journal if p['status']=='pending' and p.get('matchYmd') and p['matchYmd']<stamp[:10]}-dates)
    if older:
        idx=int(now.timestamp()//1200)%len(older)
        dates.update((older+older)[idx:idx+2])
    urls={'injuries':BASE+'basketball/nba/injuries'}
    for slug,lg in LEAGUES.items():
        urls[lg+' news']=BASE+slug+'/news'
        for day in sorted(dates):
            urls[lg+' '+day]=BASE+slug+'/scoreboard?dates='+day
    with ThreadPoolExecutor(max_workers=6) as pool:
        replies=dict(zip(urls,pool.map(get,urls.values())))
    health.update({k:s for k,(s,_) in replies.items()})
    games,news,alerts={},[],[]
    messages=v.setdefault('alertedPicks',{})
    def add(uid,sp,cat,title,body,alarm=False,time=stamp):
        news.append(dict(id=uid,time=time,sport='basketball' if sp=='BKT' else 'football',category=cat,
                         title=title,summary=body,source='ESPN' if cat!='line' else '云端巡航',unread=True))
        if alarm and uid not in messages:
            alerts.append(title)
            messages[uid]=stamp
    for k,(status,data) in replies.items():
        if status!='ok':
            continue
        try:
            if k=='injuries':
                for team in data['injuries']:
                    for item in team['injuries']:
                        dt=datetime.fromisoformat(item['date']).astimezone(CN)
                        if now-timedelta(hours=24)<=dt<=now:
                            player=(item.get('athlete') or {}).get('displayName') or team['displayName']
                            add('inj_'+str(item['id'])+'_'+item['date'],'BKT','injury',player+' · '+item['status'],
                                (item.get('shortComment') or item.get('longComment') or '')[:160],dt>now-timedelta(minutes=30),dt.strftime('%Y-%m-%d %H:%M'))
            elif k.endswith(' news'):
                for a in data['articles'][:6]:
                    title=a.get('headline','')
                    injury=bool(re.search(r'injur|ruled out|return|lineup|resting|misses|questionable|sidelined|doubtful', title,re.I))
                    add('news_'+str(a.get('id') or a.get('dataSourceIdentifier') or title),'BKT' if k.startswith('NBA') else 'FTB',
                        'injury' if injury else 'news',title,(a.get('description') or '')[:160],injury,
                        datetime.fromisoformat(a['published']).astimezone(CN).strftime('%Y-%m-%d %H:%M'))
            else:
                for game in scoreboard(data['events'],k.split()[0]):
                    games[game['eventId']]=game
        except (TypeError,KeyError,IndexError,ValueError,AttributeError):
            health[k]='bad payload'
    if 'ok' not in health.values():
        raise RuntimeError('No usable source. Existing feed retained.')
    old=v.get('teamEloOffsets',{})
    v['teamEloOffsets']={canon_team(k):a for k,a in old.items()}
    history=v.setdefault('completedScores',{})
    for g in sorted(games.values(),key=lambda x:x['matchYmd']+x['time']):
        if g['completed']:
            history[g['eventId']]=g
            evolve(v,g)
        if g['completed'] or g['phase']=='in':
            ft=g['sport']=='FTB'
            a,b=(('home','sh'),('away','sa')) if ft else (('away','sa'),('home','sh'))
            add(f"score_{g['eventId']}_{g['phase']}_{g['sa']}_{g['sh']}",g['sport'],'score',
                f"{g[a[0]]} {g[a[1]]}:{g[b[1]]} {g[b[0]]}",g['league']+(' · 完场' if g['completed'] else ' · 比赛中'),time=g['matchYmd']+' '+g['time'][-5:])
    for p in journal:
        if p['status']=='pending':
            g=next((x for x in history.values() if same(p,x)),None)
            if g and settle(p,g,stamp):
                add('grade_'+p['id'],p['sport'],'line',p['code']+' '+p['reflectionTitle'],p['reflectionText'],True)
    v['dynamicGates']=calibrate(journal)
    ids={p['id'] for p in journal}
    quotes=prices['football']+prices['basketball']
    from calendar_cache import ensure_history
    archive=ensure_history(now)
    profiles=build_profiles(quotes,games.values(),archive+list(history.values()),now.date())
    add_league_form(quotes,schedule,profiles,v,now,canon_team)
    # A cold history refresh can cross a sales deadline. Recheck the clock
    # without moving the original price timestamp or extending its lifetime.
    decision_time=datetime.now(CN)
    from replay_policy import read_scales
    v['validatedScales']=read_scales(ROOT/'cloud_engine/history/policy.json',decision_time.date())
    evaluate_quotes(quotes,games.values(),schedule,v,decision_time,profiles)
    for x in quotes:
        if any(p['status']=='pending' and same(x,p) for p in journal):
            continue
        g=next((a for a in games.values() if same(x,a)),None)
        for p in predictions(x,g,v,decision_time.strftime('%Y-%m-%d %H:%M:%S')):
            if p['id'] not in ids:
                ids.add(p['id'])
                journal.insert(0,p)
                add('new_'+p['id'],p['sport'],'line',p['shopWords'],f"赛前参考 SP {p['sp']}，请核实临场数据。",True)
    news.sort(key=lambda a:a['time'],reverse=True)
    if alerts:
        push('足篮工作台 · '+str(len(alerts))+' 条更新','\n'.join(alerts[:8]))
    # Keep all prediction history, with a rolling scoreboard window to limit phone downloads.
    v['completedScores']={k:g for k,g in history.items() if g['matchYmd']>=(now-timedelta(days=28)).date().isoformat()}
    v['alertedPicks']={k:t for k,t in messages.items() if str(t)>=(now-timedelta(days=30)).date().isoformat()}
    feed=dict(decisionVersion=2,updated_at=v['updated_at'],beijing_time=stamp,sources=health,oddsSources=odds_sources,
              marketSchedule=schedule,marketDay=now.date().isoformat(),
              sportteryFootball=prices['football'],sportteryBasketball=prices['basketball'],
              latestIntel=news[:90],games=list(games.values()),completedScores=list(v['completedScores'].values()),
              retainedArchive=journal,dynamicGates=v['dynamicGates'],xpCount=v.get('xpCount',0),ftbXpCount=v.get('ftbXpCount',0),
              teamEloOffsets=v.get('teamEloOffsets',{}),ftbEloOffsets=v.get('ftbEloOffsets',{}))
    from observations import capture,week
    feed.update(recentRecommendations=week(journal,decision_time.date()),validatedScales=v['validatedScales'])
    for path,obj in [(VAULT,v),(FEED,feed)]:
        path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')
    capture([feed],VAULT.parent/'observed')
    print(stamp,'markets',health['football'],health['basketball'],'games',len(games),'intel',len(news),
          'xp',feed['xpCount'],feed['ftbXpCount'],'errors',{k:s for k,s in health.items() if s!='ok'})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--check-odds', action='store_true', help='Interim SP check between full snapshots')
    main(parser.parse_args().check_odds)
