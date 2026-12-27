"""Independent ESPN pregame reference lines. Never used as Chinese lottery SP."""
from concurrent.futures import ThreadPoolExecutor
from math import isfinite
import re
import requests

from cloud_realtime_sniper import LEAGUES

ROOT='https://sports.core.api.espn.com/v2/sports/'
SLUG={v:k for k,v in LEAGUES.items()}


def url_for(game):
    sport,league=SLUG[game['league']].split('/')
    event=game['eventId'].split('_')[-1]
    if not re.fullmatch(r'\d{6,14}',event):
        raise ValueError('invalid event id')
    return ROOT+f'{sport}/leagues/{league}/events/{event}/competitions/{event}/odds'


def decimal(quote):
    am=float(quote['american'])
    if not isfinite(am) or abs(am)<100:
        raise ValueError('invalid moneyline')
    return round(1+(am/100 if am>0 else -100/am),4)


def read_prices(item,mode,ft):
    h,a=(item[k][mode] for k in ('homeTeamOdds','awayTeamOdds'))
    p=dict(spHome=decimal(h['moneyLine']),spAway=decimal(a['moneyLine']))
    if ft:
        p['spDraw']=decimal(item[mode]['draw'])
    else:
        line=float(h['pointSpread']['american'])
        total=float(item[mode]['total']['american'])
        if line!=-float(a['pointSpread']['american']) or not 0<abs(line)<65 or not 90<total<350:
            return
        p.update(sharpHdcLine=line,sharpTotLine=total)
    return p


def extract(game,items):
    # Pin the same book, not whichever line produces a better forecast.
    expected=url_for(game).split('espn.com')[-1]+'/100'
    for i in items:
        if (str(i.get('provider',{}).get('id'))!='100' or
                not i.get('$ref','').split('?')[0].endswith(expected)):
            continue
        result={}
        for mode in ('open','close'):
            try:
                lines=read_prices(i,mode,game['sport']=='FTB')
                if lines:
                    result[mode]=lines
            except (KeyError,ValueError,TypeError,OverflowError):
                continue
        if result:
            return result


def fetch(game):
    try:
        res=requests.get(url_for(game),timeout=(4,9),allow_redirects=False)
        if res.status_code==200:
            return extract(game,res.json()['items'])
    except (ValueError,KeyError,TypeError,AttributeError,requests.RequestException):
        pass
    return None


def update(games,cache,limit=100):
    todo=[g for g in games if g['eventId'] not in cache][:limit]
    found=0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for g,ref in zip(todo,pool.map(fetch,todo)):
            if ref:
                cache[g['eventId']]=ref
                found+=1
    print('ESPN opening/closing lines',found,'of',len(todo),'requests')
