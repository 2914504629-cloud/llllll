"""Independent public result book for every listed competition, including unmodelled leagues.

An ended coupon can confirm a result. Its untimed prices cannot retrospectively
authorize a pick. The book lives separately from the immutable pre-match quotes.
"""
from collections import defaultdict
from datetime import timedelta
import re
import requests

import bk_history
import ft_history
from cloud_realtime_sniper import canon_team
from history_store import STORE,SOURCES,read,save
from odds import BAO,PAGES,WEEK
from observations import OUT,read as observed

BOOK=STORE/'settlements'


def url(day,sp):
    if sp=='BKT':
        return bk_history.BAO_URL.format(day)
    return PAGES[BAO]['FTB']+'&matchDate='+day.strftime('%Y%m%d')


def fetch(day,sp):
    response=requests.get(url(day,sp),timeout=(4,10),allow_redirects=False)
    if response.status_code!=200 or len(response.content)>3000000:
        raise RuntimeError('No complete settlement source')
    return response.content.decode('utf8','replace')


def parse(text,day,sp):
    if sp=='FTB':
        rows=[]
        for code,item in ft_history.parse_check(text,day).items():
            sh,sa=item['score']
            if max(sh,sa)>30:
                continue
            rows.append(dict(item,code=code,time=item['start'].strftime('%m-%d %H:%M'),
                             matchYmd=str(item['start'].date()),sh=sh,sa=sa))
    else:
        rows=bk_history.parse_day(text,day,canon_team)
    out={}
    for x in rows:
        if (x['saleYmd']!=str(day) or not re.fullmatch('周'+WEEK[day.weekday()]+r'\d{3}',x['code'])
                or not str(day)<=x['matchYmd']<=str(day+timedelta(days=2))):
            continue
        if any(not x[k] or len(x[k])>64 or re.search(r'[<>|&\x00-\x1f\ufffd]',x[k])
               for k in ('league','home','away')):
            continue
        out[x['code']]={k:x[k] for k in ('matchYmd','time','home','away','league','sh','sa','sourceId')}
    return out


def refresh(end,days,limit=8,reader=fetch):
    """Only fill absent dates or previously missing results. Never upsert an existing score."""
    changes=0
    # Recent dates have priority. Rotate older gaps so an empty sales day
    # cannot repeatedly consume the entire network budget.
    recent=list(range(1,min(days,3)+1))
    older=list(range(4,days+1))
    if older:
        shift=(end.toordinal()*5)%len(older)
        older=older[shift:]+older[:shift]
    for offset in recent+older:
        day=end-timedelta(days=offset)
        path=BOOK/(day.strftime('%Y-%m')+'.json')
        month=read(path,{})
        data=month.setdefault(str(day),{})
        for sp in SOURCES:
            if sp in data and offset>3:
                continue
            if limit<=0:
                break
            limit-=1
            try:
                missing=parse(reader(day,sp),day,sp)
                if not missing:
                    print('No verified final table',day,sp)
                    continue
                old=data.setdefault(sp,dict(source=url(day,sp),results={}))['results']
                for code,row in missing.items():
                    if code not in old:
                        old[code]=row
                        changes+=1
                save(path,month)
            except (requests.RequestException,ValueError,KeyError,TypeError,RuntimeError,OSError) as err:
                print('Result book not available',day,sp,type(err).__name__)
        if limit<=0:
            break
    print('Confirmed public results added',changes)


def summary(end,days):
    counts=defaultdict(int)
    joined={}
    for offset in range(1,days+1):
        day=end-timedelta(days=offset)
        daily=read(BOOK/(day.strftime('%Y-%m')+'.json'),{}).get(str(day),{})
        for sp in SOURCES:
            counts[sp]+=len(daily.get(sp,{}).get('results',{}))
        for snapshot in observed(OUT/(str(day)+'.jsonl')):
            x=snapshot['quote']
            sp=x['sport']
            final=daily.get(sp,{}).get('results',{}).get(x['code'])
            if not final or x['saleYmd']!=str(day) or any(final[k]!=x[k] for k in ('matchYmd','time')):
                continue
            if not all(canon_team(final[k],sp)==x[k+'Key'] for k in ('home','away')):
                continue
            key='/'.join((str(day),sp,x['code']))
            joined[key]=final
    return dict(counts=dict(counts),linked=len(joined)),joined
