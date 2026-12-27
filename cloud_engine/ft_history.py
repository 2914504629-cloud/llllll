"""Public, dated Jingcai football archives. Never feed settlement dividends to the model.

500's results table has only the winning dividend. Its per-market "奖金变化" chart
has timestamped, three-way SP. Take the latest triple strictly BEFORE the stated
sales cutoff. Keep the terminal price and the result solely for integrity checks.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import json
import re
from urllib.parse import urlencode

from bs4 import BeautifulSoup
import requests

from odds import BAO, CN, FIVE, PAGES, WEEK, number, parse_bao, prices, stamp

RESULTS = 'https://zx.500star.com/jczq/kaijiang.php'
LEAGUES = {'英超','西甲','德甲','意甲','法甲','澳超','葡超'}
CHART_HEADERS = {'Accept':'application/json, text/javascript, */*; q=0.01',
                 'X-Requested-With':'XMLHttpRequest'}


def download(url, xhr=False):
    try:
        r=requests.get(url,headers=CHART_HEADERS if xhr else {},timeout=(5,10),allow_redirects=False)
        if r.status_code!=200 or len(r.content)>3_000_000:
            raise RuntimeError(f'FTB archive HTTP {r.status_code} or invalid response size')
        return r.content.decode('gb18030' if url.startswith(RESULTS) and not xhr else 'utf8','replace')
    except requests.RequestException as exc:
        raise RuntimeError('FTB archive read failed') from exc


def parse_results(text,day):
    soup=BeautifulSoup(text,'html.parser')
    marker=soup.select_one('input#date')
    if (not marker or marker.get('value')!=str(day) or '固定奖金' not in text
            or '今日总结' not in text or '让球胜平负' not in text):
        raise RuntimeError('FTB result page missing or wrong day')
    by_code={}
    for tr in soup.select('tr'):
        cells=[t.get_text(strip=True) for t in tr.find_all('td',recursive=False)]
        if len(cells)<2 or cells[1] not in LEAGUES:
            continue
        code=cells[0].replace('周天','周日')
        if len(cells)!=19 or not re.fullmatch('周'+WEEK[day.weekday()]+r'\d{3}',code):
            raise RuntimeError('FTB result table changed')
        final=re.fullmatch(r'(?:\(\d+:\d+\)\s*)?(\d+):(\d+)',cells[6])
        # No guessed scores for cancelled, postponed, unplayed or non-final rows.
        if not final or not re.fullmatch(r'[+-]?\d{1,2}',cells[4]):
            continue
        line=int(cells[4])
        home,away=cells[3],cells[5]
        if not (0<abs(line)<=10 and home!=away and all(re.fullmatch(r'[\w.· -]{1,64}',s) for s in (home,away))):
            continue
        try:
            start=stamp(cells[2],day)
        except ValueError:
            continue
        sh,sa=map(int,final.groups())
        if max(sh,sa)>30:
            continue
        ids={t.get('zid','') for t in tr.select('[zid][stat]') if t.get('stat') in ('NSPF','SPF')}
        if len(ids)!=1:
            continue
        zid=ids.pop()
        if not re.fullmatch(r'\d{1,12}',zid):
            continue
        won={}
        conflict=False
        for pool,idx,margin in [('HAD',11,sh-sa),('HHAD',8,sh-sa+line)]:
            dividend=number(cells[idx+1])
            if dividend>1:
                side=0 if margin>0 else 1 if margin==0 else 2
                if cells[idx]!='胜平负'[side]:
                    conflict=True
                won[pool]=(side,dividend)
        if not won:
            continue
        record=dict(sport='FTB',code=code,saleYmd=str(day),matchYmd=str(start.date()),
                    time=start.strftime('%m-%d %H:%M'),league=cells[1],home=home,away=away,
                    sh=sh,sa=sa,rqLine=line,sourceId=zid,start=start,won=won,conflict=conflict)
        if code in by_code and by_code[code]!=record:
            raise RuntimeError('FTB result page duplicate code')
        by_code[code]=record
    return list(by_code.values())


def parse_check(text,day):
    soup=BeautifulSoup(text,'html.parser')
    data={}
    for tr in soup.select('tr[mk][id]'):
        if not tr.get('mk','').startswith(day.strftime('%Y%m%d-')) or tr.get('end')!='true':
            continue
        try:
            item=parse_bao(tr,'FTB')
            score=tr.select_one('.d_time')
            m=re.fullmatch(r'(\d+)\s*:\s*(\d+)',score.get_text(strip=True) if score else '')
            if not m or item['close']>item['start'] or item['saleYmd']!=str(day):
                continue
            item['score']=tuple(map(int,m.groups()))
            code=item['code'].replace('周天','周日')
            if code in data and data[code]!=item:
                raise RuntimeError('FTB cross-check duplicate code')
            data[code]=item
        except (ValueError,TypeError,KeyError,IndexError,AttributeError):
            continue
    return data


def parse_chart(text,start,cutoff):
    try:
        records=json.loads(text)
    except ValueError as exc:
        raise RuntimeError('No FTB price chart JSON') from exc
    if not isinstance(records,list):
        raise RuntimeError('Invalid FTB price chart')
    data={}
    for entry in records:
        try:
            when=datetime.strptime(entry['time'],'%Y-%m-%d %H:%M').replace(tzinfo=CN)
            sp=[number(entry[k]) for k in ('win','draw','lost')]
        except (TypeError,ValueError,KeyError) as exc:
            raise RuntimeError('Malformed FTB price history') from exc
        if not start-timedelta(days=10)<=when<start:
            continue
        if not prices(sp) or (when in data and data[when]!=sp):
            data[when]=None
        else:
            data[when]=sp
    def latest(before):
        stamp=max((t for t in data if t<before),default=None)
        return (stamp.isoformat(),data[stamp]) if stamp and data[stamp] else (None,None)
    return latest(cutoff),latest(start)


def fetch_day(day,read=download,canon=None):
    """Return one row per covered fixture. [] is valid, download errors are retryable."""
    if type(day) is not date or day>=datetime.now(CN).date():
        raise ValueError('Only past Beijing sales dates are eligible')
    if canon is None:
        from cloud_realtime_sniper import canon_team as canon
    url=RESULTS+'?d='+str(day)
    check_url=PAGES[BAO]['FTB']+'&matchDate='+day.strftime('%Y%m%d')
    rows=parse_results(read(url,False),day)
    if not rows:
        return []
    checks=parse_check(read(check_url,False),day)
    if not checks:
        raise RuntimeError('FTB cutoff page missing, not a verified empty date')

    def enrich(row):
        start=row.pop('start')
        won=row.pop('won')
        check=checks.get(row['code'])
        same=bool(check and check['start']==start and check['rqLine']==row['rqLine']
                  and check['score']==(row['sh'],row['sa'])
                  and all(canon(check[k],'FTB')==canon(row[k],'FTB') for k in ('home','away')))
        if check and not same:
            row['conflict']=True
        cutoff=check['close'] if same else None
        row.update(sourceUrl=url,checkUrl=check_url,quoteSource=FIVE,quoteAt=None,
                   saleEnd=cutoff.isoformat() if cutoff else None,hadAt=None,hHadAt=None,
                   spH=None,spD=None,spA=None,spHhad=None,verifiedPools=[],verifiedBy=None,
                   singles=[],singleStatus=None,pools=[],audit={})
        if not cutoff:
            return row
        times=[]
        for pool,kind,timekey in [('HAD','nspf','hadAt'),('HHAD','spf','hHadAt')]:
            if pool not in won:
                continue
            chart=RESULTS+'?'+urlencode(dict(step='readpl',zxid=row['sourceId'],date=str(day),wtype=kind))
            (when,sp),(last,terminal)=parse_chart(read(chart,True),start,cutoff)
            side,dividend=won[pool]
            mirror=[check[k] for k in ('spH','spD','spA')] if pool=='HAD' else check['spHhad']
            row['audit'][pool]=dict(url=chart,terminalAt=last,terminalSP=terminal,
                                    dividend=dividend,checkSP=mirror if prices(mirror) else None)
            if terminal and terminal[side]!=dividend:
                row['conflict']=True
            if not sp:
                continue
            if pool=='HAD':
                row['spH'],row['spD'],row['spA']=sp
            else:
                row['spHhad']=sp
            row[timekey]=when
            times.append(when)
            row['pools'].append(pool)
            if prices(mirror) and mirror==sp:
                row['verifiedPools'].append(pool)
                row['verifiedBy']=BAO
            elif any(mirror):
                row['conflict']=True
        row['quoteAt']=max(times,default=None)
        return row

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(enrich,sorted(rows,key=lambda r:r['code'])))
