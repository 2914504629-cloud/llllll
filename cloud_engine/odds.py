"""Read public Chinese sports lottery SP pages when the primary feed is unavailable."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import re

from bs4 import BeautifulSoup
import requests

CN = timezone(timedelta(hours=8))
WEEK = '一二三四五六日'
PRIMARY = '中国体彩'
FIVE = '500彩票网'
BAO = '彩票宝'
PAGES = {
    FIVE: {'FTB': 'https://trade.500.com/jczq/index.php?playid=312&g=2',
           'BKT': 'https://trade.500.com/jclq/index.php?playid=313&g=2'},
    BAO: {'FTB': 'https://m.cpbao.com/jczq/scheme!editNew.action?playType=HT&passMode=PASS',
          'BKT': 'https://m.cpbao.com/jclq/scheme!editNew.action?playType=HT&passMode=PASS'}
}
# Each market is atomic. Never assemble the two sides of one price from different snapshots.
POOLS = {'HAD': ('spH', 'spD', 'spA'), 'HHAD': ('spHhad', 'rqLine'),
         'MNL': ('spAway', 'spHome'), 'HDC': ('spHdcAway', 'spHdcHome', 'spHdcLine'),
         'HILO': ('spOver', 'spUnder', 'spTotLine')}
EXPIRY_MIN = 60
SCORE_KEYS = ('1:0 2:0 2:1 3:0 3:1 3:2 4:0 4:1 4:2 5:0 5:1 5:2 胜其它 '
              '0:0 1:1 2:2 3:3 平其它 0:1 0:2 1:2 0:3 1:3 2:3 0:4 1:4 2:4 0:5 1:5 2:5 负其它').split()
# 500 labels and the corresponding position in the mixed-market public table.
MORE = {'FTB': [('TTG','jqs',list('01234567'),2),
                ('HAFU','bqc',[a+'-'+b for a in '310' for b in '310'],3),
                ('CRS','bf',SCORE_KEYS,4)],
        'BKT': [('WNM','sfc',[a+str(i) for a in '10' for i in range(1,7)],3)]}


def extra_sp(tr, sp, provider):
    """Keep complete additional SP pools for display, separate from model inputs."""
    data={}
    if provider==FIVE:
        more=tr.find_next_sibling('tr')
        if not more or 'bet-more-wrap' not in more.get('class',[]):
            return data
        values={(p['data-type'],p['data-value']):number(p['data-sp'])
                for p in more.select('p.sbetbtn[data-type][data-value][data-sp]')}
    else:
        tag=tr.select_one('input[id^="sps_"][value]')
        parts=tag['value'].split('|') if tag else []
    for pool,kind,keys,index in MORE[sp]:
        if provider==FIVE:
            odds=[values.get((kind,k),0) for k in keys]
        elif len(parts)>index:
            odds=[number(v) for v in parts[index].split()]
        else:
            continue
        if len(keys)==len(odds) and all(1<x<10000 for x in odds):
            data[pool]=dict(zip(keys,odds))
    return data


def number(v):
    s = str(v).strip()
    return float(s) if re.fullmatch(r'[+-]?\d{1,4}(?:\.\d{1,4})?', s) else 0.


def prices(values):
    return all(1 < p < 1000 for p in values) and .9 < sum(1/p for p in values) < 1.6


def stamp(text, sale):
    """Accept only the sales day or next day, including Dec 31 -> Jan 1."""
    for day in (sale, sale + timedelta(days=1)):
        for fmt in ('%Y-%m-%d ', '%m-%d '):
            prefix = day.strftime(fmt)
            if text.startswith(prefix) and re.fullmatch(r'\d\d:\d\d(?::\d\d)?', text[len(prefix):]):
                return datetime.fromisoformat(day.isoformat()+'T'+text[len(prefix):]).replace(tzinfo=CN)
    raise ValueError('bad local date')


def parse_five(tr, sp):
    a = tr.attrs
    sale = date.fromisoformat(a['data-processdate'])
    flags = dict(p.split(':') for p in a['data-subactive'].split(',') if p.count(':') == 1)
    raw = {(p['data-type'], p['data-value']): number(p['data-sp'])
           for p in tr.select('p.betbtn[data-type][data-value][data-sp]')}
    singles = []

    def read(name, order, pool):
        if flags.get(name+'dg') == '1':
            singles.append(pool)
        if pool not in singles and flags.get(name+'gg') != '1':
            return [0.] * len(order)
        return [raw.get((name, i), 0.) for i in order]

    item = dict(code=a['data-matchnum'], saleYmd=sale.isoformat(), home=a['data-homesxname'],
                away=a['data-awaysxname'], league=a['data-simpleleague'], sourceId=a['data-id'],
                start=stamp(a['data-matchdate']+' '+a['data-matchtime'], sale),
                close=stamp(a['data-buyendtime'], sale), singles=singles,
                closed=a.get('data-isend') != '0' or a.get('data-isactive') != '1')
    if sp == 'FTB':
        item['spH'], item['spD'], item['spA'] = read('nspf', '310', 'HAD')
        item.update(spHhad=read('spf', '310', 'HHAD'), rqLine=number(a.get('data-rangqiu')))
    else:
        # 2 = away, 1 = home. The handicap belongs to the home team.
        item['spAway'], item['spHome'] = read('sf', '21', 'MNL')
        item['spHdcAway'], item['spHdcHome'] = read('rfsf', '21', 'HDC')
        item['spOver'], item['spUnder'] = read('dxf', '12', 'HILO')
        item.update(spHdcLine=number(a.get('data-rangfen')), spTotLine=number(a.get('data-yszf')))
    item['otherSP']=extra_sp(tr,sp,FIVE)
    return item


def parse_bao(tr, sp):
    day, num = tr['mk'].split('-')
    sale = datetime.strptime(day, '%Y%m%d').date()
    id_ = tr['id'].removeprefix('tr_')
    code = tr.select_one('td.show').get_text(strip=True)
    if code[2:] != num or not id_.isdigit():
        raise ValueError('bad identity')
    start = tr.select_one('.b_time')['title'].split('：')[-1]
    item = dict(code=code, saleYmd=sale.isoformat(), home=tr.select_one('.team .home').get_text(strip=True),
                away=tr.select_one('.team .guest').get_text(strip=True), league=tr.select_one('.ls').get_text(strip=True),
                sourceId=id_, start=stamp(start, sale), close=stamp(tr['endtime'], sale), singles=[],
                closed=tr.get('end') != 'false' or tr.get('s') != '1')
    raw = {li['id']: number(li.span.get_text(strip=True)) for li in tr.select('li.p[id]') if li.span}

    def read(pool, n=2):
        return [raw.get(f'{pool}_{id_}_{i}', 0.) for i in range(n)]

    if sp == 'FTB':
        item['spH'], item['spD'], item['spA'] = read('fspf', 3)
        item.update(spHhad=read('spf', 3), rqLine=number(tr.get('rq')))
    else:
        item['spAway'], item['spHome'] = read('sf')
        item['spHdcAway'], item['spHdcHome'] = read('rfsf')
        item['spOver'], item['spUnder'] = read('dxf')
        total = tr.select_one('span.dxf')
        item.update(spHdcLine=number(tr.get('rq')), spTotLine=number(total.get_text(strip=True) if total else 0))
    item['otherSP']=extra_sp(tr,sp,BAO)
    return item


def normalize(row, sp, provider, now, canon):
    x = dict(row)
    code = x['code'].replace('周天', '周日')
    if not re.fullmatch(r'周[一二三四五六日]\d{3}', code):
        return
    if provider == PRIMARY:
        start = datetime.fromisoformat(x['matchYmd']+'T'+x['time'][-5:]).replace(tzinfo=CN)
        day = start.date()
        if WEEK[day.weekday()] != code[1]:
            day -= timedelta(days=1)
        x['saleYmd'] = day.isoformat()
        raw_end = x.pop('endTime', '')
        close = stamp(raw_end, day) if raw_end else start
    else:
        start, close = x.pop('start'), x.pop('close')
    sale = date.fromisoformat(x['saleYmd'])
    if not (now < start <= now + timedelta(days=7) and sale <= start.date() <= sale + timedelta(days=1)
            and WEEK[sale.weekday()] == code[1] and close <= start):
        return
    if not all(isinstance(x[k], str) and 0 < len(x[k].strip()) <= 64 and
               not re.search(r'[<>&"`\x00-\x1f\ufffd]', x[k]) for k in ('home', 'away', 'league')):
        return
    x.update(sport=sp, code=code, matchYmd=start.date().isoformat(), time=start.strftime('%m-%d %H:%M'),
             homeKey=canon(x['home'], sp), awayKey=canon(x['away'], sp), quoteSource=provider,
             closed=bool(x.get('closed') or close <= now), saleEnd=close.isoformat(),
             fetchedAt=now.isoformat(timespec='seconds'), expiresAt=(now+timedelta(minutes=EXPIRY_MIN)).isoformat(timespec='seconds'))
    if x['homeKey'] == x['awayKey'] or not x['homeKey'] or not x['awayKey']:
        return
    valid = []
    for pool, fields in POOLS.items():
        values = [number(x.get(k)) for k in fields]
        if pool == 'HHAD':
            vals = [number(p) for p in x.get('spHhad', [])]
            line = values[-1]
            ok = sp == 'FTB' and len(vals) == 3 and prices(vals) and 1 <= abs(line) <= 10 and line.is_integer()
            values = [vals, line] if ok else [[0., 0., 0.], 0.]
        else:
            ok = (sp == 'FTB') == (pool == 'HAD')
            if pool in ('HDC', 'HILO'):
                line = values[-1]
                ok = ok and prices(values[:-1]) and (0 < abs(line) <= 100 if pool == 'HDC' else 20 <= line <= 500)
            else:
                ok = ok and prices(values)
            if not ok:
                values = [0.] * len(fields)
        x.update(zip(fields, values))
        if ok:
            valid.append(pool)
    if valid or x.get('otherSP'):
        x.update(pools=valid, singles=[p for p in valid if p in x['singles']])
        return x


def read_rows(items, sp, provider, now, canon, parse):
    rows = {}
    for item in items:
        try:
            x = normalize(parse(item, sp), sp, provider, now, canon)
            if x:
                key = (x['saleYmd'], x['code'])
                if key in rows and rows[key] != x:
                    rows[key] = None
                else:
                    rows[key] = x
        except (ValueError, TypeError, KeyError, AttributeError, IndexError):
            continue
    return {k: v for k, v in rows.items() if v}


def download(provider, sp, now, canon):
    try:
        try:
            response = requests.get(PAGES[provider][sp], timeout=(5, 12), allow_redirects=False)
        except requests.Timeout:
            # Retry a transport timeout once. Never retry an HTTP rejection or
            # substitute an older quote to make the two providers look aligned.
            response = requests.get(PAGES[provider][sp], timeout=(5, 15), allow_redirects=False)
        if response.status_code != 200:
            return 'HTTP '+str(response.status_code), {}
        if int(response.headers.get('Age', 0)) > 1800:
            return 'stale', {}
        if response.headers.get('Date'):
            date_header = parsedate_to_datetime(response.headers['Date'])
            if abs((now-date_header).total_seconds()) > 1800:
                return 'stale', {}
        if len(response.content) > 5_000_000:
            return 'oversize', {}
        html = response.content.decode('gb18030' if provider == FIVE else 'utf-8', errors='replace')
        soup = BeautifulSoup(html, 'html.parser')
        tags = soup.select('tr.bet-tb-tr' if provider == FIVE else 'tr[mk][id]')
        rows = read_rows(tags, sp, provider, now, canon, parse_five if provider == FIVE else parse_bao)
        return ('ok' if rows else 'empty' if tags else 'no rows'), rows
    except (requests.RequestException, ValueError, TypeError, OverflowError, IndexError) as error:
        return type(error).__name__, {}


def resolve(sp, primary, status, now, canon, expected=()):
    """Keep official rows authoritative. Check public SP for absent fixtures only."""
    primary = list(primary) if status == 'ok' else []
    rows = read_rows(primary, sp, PRIMARY, now, canon, lambda row, _: row) if status == 'ok' else {}
    info = dict(primary=status if rows or status != 'ok' else 'empty', fallback={}, checked=0, conflicts=0)
    # A partial response can contain only yesterday's last NBA game. A closed
    # fixture may have no prices at all and thus be absent from normalized rows.
    closed = {(str(x.get('code','')).replace('周天','周日'), x.get('matchYmd'))
              for x in primary if x.get('closed')}
    if closed:
        info['officialStops'] = sorted([code,day] for code,day in closed
                                      if re.fullmatch(r'周[一二三四五六日]\d{3}',code)
                                      and re.fullmatch(r'\d{4}-\d{2}-\d{2}',str(day)))
    gaps = set(expected).difference(rows)
    official_keys = set(rows)
    if not rows or gaps:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = {k: pool.submit(download, k, sp, now, canon) for k in PAGES}
            for source, job in jobs.items():
                state, extra = job.result()
                info['fallback'][source] = dict(status=state, rows=len(extra), url=PAGES[source][sp])
                for key, other in extra.items():
                    if (official_keys and key not in gaps) or (key[1], other['matchYmd']) in closed:
                        continue
                    if key not in rows:
                        rows[key] = other
                        continue
                    x = rows[key]
                    common = set(x['pools']) & set(other['pools'])
                    x['saleEnd'] = min(x['saleEnd'], other['saleEnd'])
                    x['closed'] |= other['closed']
                    more=x.get('otherSP',{})
                    also=other.get('otherSP',{})
                    x['verifiedExtras']=[p for p in more if more[p]==also.get(p)]
                    x['disputedExtras']=[p for p in more if p in also and more[p]!=also[p]]
                    disputed = sorted(pool for pool in common if any(x[k] != other[k] for k in POOLS[pool]))
                    if ((not common and not x['verifiedExtras']) or any(x[k] != other[k] for k in ('homeKey', 'awayKey', 'time', 'matchYmd'))
                            or disputed):
                        # Changed prices or ambiguous fixtures are display-only until the next check.
                        x['conflict'] = True
                        x['conflictPools'] = disputed
                        x['conflictSource'] = source
                        x['conflictValues'] = {k: other[k] for p in disputed for k in POOLS[p] if x[k] != other[k]}
                        info['conflicts'] += 1
                        continue
                    x['verifiedBy'] = source
                    x['verifiedPools'] = sorted(common)
                    info['checked'] += 1
        if official_keys:
            # A mirror cannot confirm that an omitted fixture is currently for sale.
            # Keep these prices visible, but out of both automatic pick engines.
            for key in set(rows).difference(official_keys):
                rows[key].update(conflict=True, unconfirmedByPrimary=True)
            info['conflicts'] = sum(bool(x.get('conflict')) for x in rows.values())
    data = sorted(rows.values(), key=lambda x: (x['saleYmd'], x['code']))
    info.update(providers=sorted({x['quoteSource'] for x in data}), count=len(data),
                closed=sum(x['closed'] for x in data))
    print('SP', sp, 'official', info['primary'], 'mirrors',
          {k: v['status']+' '+str(v['rows']) for k, v in info['fallback'].items()},
          'rows', len(data), 'checked', info['checked'], 'closed', info['closed'], 'conflicts', info['conflicts'])
    return data, info
