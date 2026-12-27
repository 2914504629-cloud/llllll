"""Display-only results for competitions without independent pregame lines."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date,timedelta
import re

from bs4 import BeautifulSoup
import requests

from form import record

BASE='https://www.jingcai.com/'
COMP={'西篮甲':'9','德篮甲':'10'}


def fetch(path):
    try:
        r=requests.get(BASE+path,timeout=(4,8),allow_redirects=False)
        if r.status_code==200 and len(r.content)<=2000000:
            return BeautifulSoup(r.content.decode('utf8'),'html.parser')
    except (requests.RequestException,ValueError):
        pass
    return None


def standings(soup,league,canon):
    output={}
    if not soup or not soup.title or not soup.title.get_text(strip=True).startswith(league):
        return output
    for table in soup.select('.m-model-table2'):
        head=table.select_one('.tr')
        if not head or '近10场' not in head.get_text():
            continue
        for r in table.select('.tr'):
            t=[e.get_text(strip=True) for e in r.select(':scope > .txt')]
            if len(t)!=10 or not re.fullmatch(r'\d+/\d+',t[2]) or not re.fullmatch(r'\d+-\d+',t[8]):
                continue
            w,l=map(int,t[2].split('/'))
            rw,rl=map(int,t[8].split('-'))
            if rw+rl!=min(10,w+l) or rw>w or rl>l:
                continue
            key=canon(t[1])
            output[key]=dict(n=w+l,w=w,d=0,l=l,recent=dict(n=rw+rl,w=rw,d=0,l=rl))
    return output


def detail(soup,row,table,today,canon):
    if not soup:
        return
    def text(selector):
        e=soup.select_one(selector)
        return e.get_text(strip=True) if e else ''
    league,h,a=row['league'],row['homeKey'],row['awayKey']
    expected=league+' '+row['matchYmd']+' '+row['time'][-5:]
    if text('.m-match .centre .num2')!=expected or text('.m-match .centre .num1')!='VS':
        return
    if text('.m-match .left .name')!='（客）'+row['away'] or text('.m-match .right .name')!=row['home']+'（主）':
        return
    for side,k in [('left',a),('right',h)]:
        # Require agreement between the league table and this fixture's own record.
        if k not in table or canon(text('.in-block .'+side+' .f-flex span'))!=k:
            return
        total=[td.get_text(strip=True) for td in soup.select('.in-block .'+side+' tr:nth-of-type(2) td')]
        if total[:4]!=['总',*[str(table[k][f]) for f in ('n','w','l')]]:
            return
    games={}
    for r in soup.select('[data-tabct="30场-全场"] .m-table-history .row'):
        t=[e.get_text(strip=True) for e in r.select(':scope > div')]
        if len(t)!=7 or t[0]!=league or not re.fullmatch(r'\d{1,3}:\d{1,3}',t[3]):
            continue
        try:
            day=date.fromisoformat(t[1])
        except ValueError:
            continue
        if not today-timedelta(days=365)<=day<today:
            continue
        left,right=canon(t[2]),canon(t[4])
        x,y=map(int,t[3].split(':'))
        if {left,right}!={h,a} or x==y or min(x,y)<=0:
            continue
        points=(x,y) if left==h else (y,x)
        if games.setdefault(day,points)!=points:
            return
    meetings=record([(d,a,*score) for d,score in games.items()])
    return dict(source='竞彩网',asOf=str(today),league=league,homeKey=h,awayKey=a,home=table[h],away=table[a],
                h2h=meetings if soup.select_one('[data-tabct="30场-全场"] .m-table-history') else None,
                issue='缺少本场独立篮球数据')


def add_league_form(quotes,board,profiles,vault,now,canon):
    # Cache validated summaries for this Beijing day, never prices or HTML.
    today=now.date()
    cache={k:v for k,v in vault.get('leagueForm',{}).items() if v.get('asOf')==str(today)}
    index={tuple(x[k] for k in ('sport','saleYmd','code')):i for i,x in enumerate(quotes)}
    jobs=[]
    for r in board:
        if r['sport']!='BKT' or r['league'] not in COMP or not re.fullmatch(r'\d{1,12}',r.get('detailId','')):
            continue
        i=index.get(('BKT',r['saleYmd'],r['code']))
        if i is None or profiles[i] or not r['scheduled'] or r['matchYmd']+' '+r['time'][-5:]<=now.strftime('%Y-%m-%d %H:%M'):
            continue
        if any(r[k]!=quotes[i][k] for k in ('homeKey','awayKey','time','matchYmd')):
            continue
        key='|'.join(r[k] for k in ('league','detailId','matchYmd','time','homeKey','awayKey'))
        if key in cache:
            profiles[i]=cache[key]
        else:
            jobs.append((i,r,key))
    if jobs:
        with ThreadPoolExecutor(max_workers=3) as pool:
            tables={lg:pool.submit(fetch,'data/basketball/comp-'+COMP[lg]) for lg in set(r['league'] for _,r,_ in jobs)}
            records={lg:standings(job.result(),lg,canon) for lg,job in tables.items()}
            tasks=[pool.submit(fetch,'live/basketballdetail-'+r['detailId']+'.html') for _,r,_ in jobs]
            for (i,r,key),job in zip(jobs,tasks):
                data=detail(job.result(),r,records[r['league']],today,canon)
                if data:
                    profiles[i]=cache[key]=data
    vault['leagueForm']=cache
    print('League form:',len(cache),'verified summaries,',len(jobs),'requested')
