"""Public, sales-day basketball result archives. Never used for live offers.

A settled CPBao coupon is a historical close proxy, not a timed observation.
For recent NBA fixtures only, reconcile it to 500's result board and published
change log. An unverified or contradictory quote cannot become timestamped.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import re
import requests
from bs4 import BeautifulSoup

from odds import BAO, CN, FIVE, POOLS, WEEK, number, parse_bao, parse_five, prices

BAO_URL = 'https://m.cpbao.com/jclq/scheme!editNew.action?playType=HT&passMode=PASS&matchDate={:%Y%m%d}'
BOARD_URL = 'https://trade.500.com/jclq/?playid=313&g=2&date={}'
CHANGE_URL = ('https://trade.500.com/interface/request.php?q=public.readfile&step=readpl'
              '&lotid=47&playid={}&zxid={}&date={}')
CHANGE = {'MNL': (274, ('lost','win')), 'HDC': (275, ('lost','win','rangfen')),
          'HILO': (277, ('big','small','yszf'))}
BAD_ROW = (KeyError, ValueError, TypeError, IndexError, AttributeError)


def _get(url, encoding='utf8'):
    response = requests.get(url, timeout=(4,8), allow_redirects=False)
    if response.status_code != 200:
        return 'HTTP '+str(response.status_code), ''
    if len(response.content) > 2000000:
        return 'oversize', ''
    return 'ok', response.content.decode(encoding, 'replace')


def _scores(text):
    match = re.fullmatch(r'(\d{1,3})\s*[:：]\s*(\d{1,3})', text)
    if match:
        sa, sh = map(int, match.groups())
        if 0 < min(sa,sh) and max(sa,sh) < 300 and sa != sh:
            return sa, sh
    raise ValueError('unconfirmed final')


def _identity(x, day, canon):
    code = x['code'].replace('周天','周日')
    if x['saleYmd'] != day.isoformat() or not re.fullmatch('周'+WEEK[day.weekday()]+r'\d{3}',code):
        raise ValueError('sales date')
    if not x['sourceId'].isdigit() or x['close'] > x['start']:
        raise ValueError('invalid cutoff')
    if not all(0<len(x[k])<=64 and not re.search(r'[<>&"`\x00-\x1f\ufffd]',x[k]) for k in ('home','away','league')):
        raise ValueError('unexpected team')
    h,a = canon(x['home'],'BKT'),canon(x['away'],'BKT')
    if not h or not a or h == a:
        raise ValueError('unresolved teams')
    x.update(code=code,homeKey=h,awayKey=a,sport='BKT',matchYmd=x['start'].date().isoformat(),
             time=x['start'].strftime('%m-%d %H:%M'))


def _valid(pool,values):
    if not prices(values[:2]):
        return False
    if pool == 'HDC':
        return 0 < abs(values[2]) <= 100
    if pool == 'HILO':
        return 20 <= values[2] <= 500
    return True


def parse_day(html,day,canon):
    """Preserve confirmed finals even where the publisher has cleared old prices."""
    rows = {}
    for tr in BeautifulSoup(html,'html.parser').select('tr[mk][id][end="true"]'):
        try:
            x = parse_bao(tr,'BKT')
            _identity(x,day,canon)
            x['sa'], x['sh'] = _scores(tr.select_one('.d_time strong').get_text(strip=True))
            x.update(sourceUrl=BAO_URL.format(day),quoteSource=BAO,
                     saleEnd=x.pop('close').isoformat(),kickoff=x.pop('start').isoformat(),
                     verifiedBy='',pools=[],verifiedPools=[],verifiedExtras=[],conflict=False,
                     timestamped=False,quoteTime=None,quoteTimes={})
            for pool in CHANGE:
                keys = POOLS[pool]
                if _valid(pool,[x[k] for k in keys]):
                    x['pools'].append(pool)
                else:
                    for k in keys[:2]:
                        x[k] = None
                    if len(keys)==3 and not x[keys[2]]:
                        x[keys[2]] = None
            code=x['code']
            rows[code]=x if code not in rows else None
        except BAD_ROW:
            continue
    return [x for x in rows.values() if x]


def parse_board(html,day,canon):
    rows={}
    for tr in BeautifulSoup(html,'html.parser').select('tr.bet-tb-tr[data-isend="1"]'):
        try:
            x=parse_five(tr,'BKT')
            _identity(x,day,canon)
            x['sa'], x['sh']=_scores(tr.select_one('.score').get_text(strip=True))
            code=x['code']
            rows[code]=x if code not in rows else None
        except BAD_ROW:
            continue
    return rows


def _changes(item):
    """Return last published pre-kickoff change, never a post-event timestamp."""
    x, peer, pool = item
    play,fields=CHANGE[pool]
    url=CHANGE_URL.format(play,peer['sourceId'],x['saleYmd'])
    try:
        import json
        status,body=_get(url,'gb18030')
        if status!='ok':
            return
        payload=json.loads(body)
        if str(payload.get('code'))!='100' or not isinstance(payload.get('list'),list):
            return
        changes={}
        for r in payload['list']:
            when=datetime.strptime(r['time'],'%Y-%m-%d %H:%M').replace(tzinfo=CN)
            if (when >= min(peer['start'],peer['close'],datetime.fromisoformat(x['saleEnd']))
                    or when < peer['start']-timedelta(days=7)):
                continue
            vals=tuple(number(r[field]) for field in fields)
            if not _valid(pool,vals) or changes.setdefault(when,vals)!=vals:
                return
        if changes:
            latest=max(changes)
            return latest.isoformat(),changes[latest]
    except BAD_ROW + (requests.RequestException,):
        return


def reconcile(rows,board,day):
    jobs=[]
    for x in rows:
        if x['league'] not in ('NBA','美职篮'):
            continue
        peer=board.get(x['code'])
        if not peer:
            if x['code'] in board:
                x['conflict']=True
            continue
        x.update(verificationUrl=BOARD_URL.format(day),verificationId=peer['sourceId'])
        if any(x[k]!=peer[k] for k in ('homeKey','awayKey','matchYmd','time','sh','sa')):
            x['conflict']=True
            continue
        x.update(verifiedBy=FIVE,singles=peer['singles'],saleEnd=min(x['saleEnd'],peer['close'].isoformat()))
        for pool in x['pools']:
            keys=POOLS[pool]
            if _valid(pool,[peer[k] for k in keys]):
                if any(x[k]!=peer[k] for k in keys):
                    x['conflict']=True
                else:
                    x['verifiedPools'].append(pool)
        if x['otherSP'].get('WNM') and peer['otherSP'].get('WNM'):
            if x['otherSP']['WNM']!=peer['otherSP']['WNM']:
                x['conflict']=True
            else:
                x['verifiedExtras'].append('WNM')
        if not x['conflict'] and set(x['verifiedPools'])==set(CHANGE):
            jobs.extend((x,peer,pool) for pool in CHANGE)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for (x,peer,key),result in zip(jobs,pool.map(_changes,jobs)):
            if not result:
                continue
            stamp,values=result
            if tuple(x[k] for k in POOLS[key])!=values:
                x['conflict']=True
                continue
            x['quoteTimes'][key]=stamp
    for x in rows:
        if not x['conflict'] and set(x['quoteTimes'])==set(CHANGE):
            x['timestamped']=True
            x['quoteTime']=max(x['quoteTimes'].values())
    return rows


def fetch_day(day:date,canon):
    """Return (status, rows). No fabricated SP, change time or single eligibility."""
    try:
        status,html=_get(BAO_URL.format(day))
        if status!='ok':
            return status,[]
        rows=parse_day(html,day,canon)
    except BAD_ROW + (requests.RequestException,) as exc:
        return type(exc).__name__,[]
    if not rows:
        return 'empty',[]
    if 0 <= (datetime.now(CN).date()-day).days <= 6:
        try:
            status,html=_get(BOARD_URL.format(day),'gb18030')
            if status=='ok':
                reconcile(rows,parse_board(html,day,canon),day)
        except BAD_ROW + (requests.RequestException,):
            pass
    return 'ok',rows
