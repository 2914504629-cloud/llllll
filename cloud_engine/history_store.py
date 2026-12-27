"""Public archive data. Older incomplete prices are never used as live data."""
from collections import defaultdict
from datetime import datetime,timedelta,date
from pathlib import Path
import json
import sys

from cloud_realtime_sniper import ROOT,canon_team,CN
from form import archived_team,eligible,finals
from replay_ref import update
import observations

STORE=ROOT/'cloud_engine/history'
DAYS=STORE/'days'
SOURCES={'FTB':('HAD','HHAD'),'BKT':('MNL','HDC','HILO')}


def read(path,default=None):
    return json.loads(path.read_text('utf8')) if path.exists() else default


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    content=(json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False,sort_keys=True)+'\n').encode()
    if not path.exists() or path.read_bytes()!=content:
        path.write_bytes(content)


def index_games():
    rows=[g for f in (ROOT/'docs/calendar').glob('??????.json')
          for games in read(f)['leagues'].values() for g in games]
    rows.extend(read(ROOT/'cloud_engine/memory_vault.json')['completedScores'].values())
    unique=finals(rows)
    valid=set(unique)
    index=defaultdict(dict)
    for g in rows:
        if not eligible(g):
            continue
        league=g['league']
        h,a=[archived_team(league,g[k]) for k in ('homeKey','awayKey')]
        if (g['sport'],league,date.fromisoformat(g['matchYmd']),h,a,g['sh'],g['sa']) not in valid:
            continue
        key=(g['sport'],g['matchYmd'],h,a)
        index[key][g['eventId']]=dict(g,homeKey=h,awayKey=a)
    return unique,{k:list(v.values())[0] for k,v in index.items() if len(v)==1}


def resolve(row,index):
    sp=row['sport']
    teams=[canon_team(row[k],sp) for k in ('home','away')]
    game=index.get((sp,row['matchYmd'],*teams))
    if not game or game['time']!=row['time']:
        return None
    if sp=='FTB' and game['league']!=row['league']:
        return None
    if (row.get('sh'),row.get('sa'))!=(game['sh'],game['sa']):
        return None
    return game


def fetch(day,sp):
    if sp=='FTB':
        from ft_history import fetch_day
        return fetch_day(day)
    from bk_history import fetch_day
    status,rows=fetch_day(day,canon_team)
    if status!='ok':
        raise RuntimeError('BKT archive '+status)
    return [x for x in rows if x['league'] in ('NBA','美职篮')]


def collect(end,days,limit):
    """Retry missing dates. Existing valid day records are immutable."""
    left=limit
    for offset in range(days):
        day=end-timedelta(days=1+offset)
        path=DAYS/(str(day)+'.json')
        data=read(path,{})
        for sp in SOURCES:
            if sp in data or left<=0:
                continue
            left-=1
            try:
                rows=fetch(day,sp)
                if any(x['saleYmd']!=str(day) or x['sport']!=sp for x in rows):
                    raise ValueError('invalid archive')
                data[sp]=rows
                save(path,data)
                print('Archived',day,sp,len(rows))
            except (RuntimeError,ValueError,KeyError,TypeError,OSError) as err:
                print('Archive unavailable',day,sp,type(err).__name__)
        if left<=0:
            break


def observed_for(day,index):
    """First eligible in-session snapshot per match, regardless of model outcome."""
    locked={}
    for row in observations.read(observations.OUT/(str(day)+'.jsonl')):
        x,g,b=row['quote'],row.get('game'),row.get('listing')
        if not g or not b or b.get('state')!='priced' or x['saleYmd']!=str(day):
            continue
        if x.get('conflict') or x.get('disputedExtras') or x.get('fixtureMismatch') or x.get('unconfirmedByPrimary'):
            continue
        sp=x['sport']
        official=x.get('quoteSource')=='中国体彩'
        if not official and (not x.get('verifiedBy') or x['verifiedBy']==x['quoteSource'] or
                not set(SOURCES[sp]).issubset(x.get('verifiedPools',[]))):
            continue
        if not set(SOURCES[sp]).issubset(x.get('pools',[])):
            continue
        game=index.get((sp,x['matchYmd'],x['homeKey'],x['awayKey']))
        if not game or game['eventId']!=g['eventId'] or game['time']!=x['time']:
            continue
        if any(g[k]!=x[k] or b.get(k)!=x[k] for k in ('time','matchYmd','sport','homeKey','awayKey')):
            continue
        if b.get('saleYmd')!=x['saleYmd'] or b.get('code')!=x['code']:
            continue
        stamp=datetime.fromisoformat(x['fetchedAt'])
        if stamp.astimezone(CN).date()!=day or stamp>=datetime.fromisoformat(x['saleEnd']):
            continue
        if (min(g.get('spHome') or 0,g.get('spAway') or 0)<=1 or
                (sp=='FTB' and (g.get('spDraw') or 0)<=1) or
                (sp=='BKT' and not (g.get('sharpTotLine') and g.get('sharpHdcLine')))):
            continue
        keys=('spHome','spAway','spDraw','sharpHdcLine','sharpTotLine')
        record=dict(x,observed=True,observedRef={k:g[k] for k in keys if k in g})
        locked.setdefault(game['eventId'],(record,game))
    return locked


def load(end,days,index,refresh=False):
    rows=[]
    missing=[]
    refs=read(STORE/'refs.json',{})
    needed={}
    for i in range(days,0,-1):
        day=end-timedelta(days=i)
        item=read(DAYS/(str(day)+'.json'),{})
        locked=observed_for(day,index)
        rows.extend(locked.values())
        protected={(x['sport'],x['code']) for x,_ in locked.values()}
        for sp in SOURCES:
            if sp not in item:
                missing.append([str(day),sp])
            for x in item.get(sp,[]):
                g=resolve(x,index)
                if (sp,x['code']) in protected or g and g['eventId'] in locked:
                    continue
                if g:
                    needed[g['eventId']]=g
                rows.append((x,g))
    if refresh:
        update(list(reversed(needed.values())),refs,limit=100)
        save(STORE/'refs.json',refs)
    return rows,refs,missing
