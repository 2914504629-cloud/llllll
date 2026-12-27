"""Independent sales-day board. A fixture listing never implies that betting is open."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import re

from bs4 import BeautifulSoup
import requests

from odds import WEEK, stamp

BOARD = 'https://www.jingcai.com/{}-{}.html'
TABS = {'FTB':'footballlive_zqjc','BKT':'basketballlive_lqjc'}


def url_for(sp, day):
    return BOARD.format(TABS[sp], day.strftime('%Y%m%d'))


def identity(x):
    return x['saleYmd'], x['code']


def parse_board(html, sp, day, canon):
    soup=BeautifulSoup(html, 'html.parser')
    current=soup.select_one('a.date.on[href]')
    if not current or current['href'].split('/')[-1]!=url_for(sp,day).split('/')[-1]:
        raise ValueError('Wrong sales day')
    ft=sp=='FTB'
    result={}
    for item in soup.select('li.td .th' if ft else 'div.m-team .left'):
        try:
            def read(selector):
                return item.select_one(selector).get_text(strip=True)
            code=read('.col' if ft else '.row1 > span').replace('周天','周日')
            if not re.fullmatch('周'+WEEK[day.weekday()]+r'\d{3}',code):
                continue
            league=read('.competition')
            time=read('.time1' if ft else '.row1 > span:nth-of-type(3)')
            start=stamp(time,day)
            home=read('.home .name' if ft else '.row3 .name')
            away=read('.away .name' if ft else '.row2 .name')
            if not all(0<len(v)<=64 and not re.search(r'[<>&"`\x00-\x1f\ufffd]',v) for v in (league,home,away)):
                continue
            hk,ak=canon(home,sp),canon(away,sp)
            if not hk or not ak or hk==ak:
                continue
            key=(day.isoformat(),code)
            row=dict(sport=sp,code=code,saleYmd=day.isoformat(),matchYmd=start.date().isoformat(),
                     time=start.strftime('%m-%d %H:%M'),home=home,away=away,homeKey=hk,awayKey=ak,
                     league=league,scheduled=read('.type' if ft else '.status')=='未开赛')
            if not ft and league in ('西篮甲','德篮甲'):
                link=item.find_parent('a',class_='link')
                match=re.fullmatch(r'https://www\.jingcai\.com/live/basketballdetail-(\d{1,12})\.html',
                                   link.get('href','') if link else '')
                if match:
                    row['detailId']=match.group(1)
            result[key]=row if key not in result or result[key]==row else None
        except (ValueError,TypeError,KeyError,IndexError,AttributeError):
            continue
    return [r for _,r in sorted(result.items()) if r]


def fetch_day(sp,day,canon):
    url=url_for(sp,day)
    try:
        res=requests.get(url,timeout=(5,10),allow_redirects=False)
        if res.status_code!=200:
            return 'HTTP '+str(res.status_code),[]
        if len(res.content)>5_000_000:
            return 'oversize',[]
        rows=parse_board(res.content.decode('utf-8','replace'),sp,day,canon)
        return ('ok' if rows else 'empty'),rows
    except (requests.RequestException,ValueError,TypeError) as exc:
        return type(exc).__name__,[]


def collect_board(now,canon):
    # Use the sales day in the page, never infer it from a fixed midnight cutoff.
    dates=[now.date()+timedelta(days=n) for n in (0,-1,1)]
    pairs=[(sp,day) for day in dates for sp in TABS]
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs={(sp,day):pool.submit(fetch_day,sp,day,canon) for sp,day in pairs}
        return {(sp,day):job.result() for (sp,day),job in jobs.items()}


def reconcile_board(board,prices,details,now):
    """Keep missing, started, closed and disputed rows separate from usable SP."""
    listing=[]
    for name,sp in [('football','FTB'),('basketball','BKT')]:
        coverage={}
        quotes={identity(x):x for x in prices[name]}
        for (sport,day),(status,rows) in board.items():
            if sport!=sp:
                continue
            key=day.isoformat()
            summary=dict(status=status,url=url_for(sp,day),listed=len(rows),started=0,priced=0,
                         missing=[],disputed=[],closed=[],crossMidnight=0,extra=[])
            coverage[key]=summary
            indexed=set()
            for row in rows:
                indexed.add(identity(row))
                item=dict(row)
                listing.append(item)
                price=quotes.get(identity(row))
                summary['crossMidnight']+=int(row['matchYmd']!=key)
                started=row['matchYmd']+' '+row['time'][-5:]<=now.strftime('%Y-%m-%d %H:%M')
                if started or not row['scheduled']:
                    summary['started']+=int(started)
                    item['state']='started' if started else 'unconfirmed'
                    if price:
                        price['closed']=True
                        summary['closed'].append(row['code'])
                    continue
                if not price:
                    if [row['code'],row['matchYmd']] in details[name].get('officialStops',[]):
                        summary['closed'].append(row['code'])
                        item.update(state='closed',closed=True)
                        continue
                    summary['missing'].append(row['code'])
                    item['state']='waiting'
                    continue
                # Non-NBA publications use different abbreviations. Check the day, code
                # and exact start, and always enforce home/away order for NBA games.
                wrong_time=any(price[k]!=row[k] for k in ('time','matchYmd'))
                wrong_side=price['homeKey']==row['awayKey'] or price['awayKey']==row['homeKey']
                nba_mismatch=row['league']=='NBA' and any(row[k]!=price[k] for k in ('homeKey','awayKey'))
                if wrong_time or wrong_side or nba_mismatch:
                    price['conflict']=True
                    price['fixtureMismatch']=True
                summary['priced']+=1
                if price.get('conflict'):
                    summary['disputed'].append(row['code'])
                if price['closed']:
                    summary['closed'].append(row['code'])
                item['state']='closed' if price['closed'] else 'disputed' if price.get('conflict') else 'priced'
            summary['extra']=[code for sale,code in quotes if sale==key and (sale,code) not in indexed]
            if day==now.date():
                print('Sales day',key,sp,status,'listed',len(rows),'quoted',summary['priced'],
                      'pending',len(summary['missing']),'next day',summary['crossMidnight'])
        details[name].update(bySaleDate=coverage,closed=sum(x['closed'] for x in prices[name]),
                             conflicts=sum(bool(x.get('conflict')) for x in prices[name]))
    return listing
