"""Monthly ESPN snapshots for the Pages date picker, including browsers without CORS."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import argparse
import json
from cloud_realtime_sniper import BASE, LEAGUES, CN, ROOT, get, scoreboard

OUT = ROOT/'docs/calendar'


def shift(month, delta):
    y,m=divmod(int(month[:4])*12+int(month[4:])-1+delta,12)
    return f'{y:04d}{m+1:02d}'


def save(month,data):
    f=OUT/(month+'.json')
    content=json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n'
    if not f.exists() or f.read_text('utf-8')!=content:
        f.write_text(content,encoding='utf-8')


def fetch_month(month,slug,league):
    status,obj=get(BASE+slug+'/scoreboard?dates='+month+'&limit=500')
    if status!='ok' or not isinstance(obj.get('events'),list):
        return None
    events=list(scoreboard(obj['events'],league))
    if obj['events'] and not events:
        return None
    return sorted(events,key=lambda g:g['matchYmd']+g['time']+g['eventId'])


def read_month(month):
    f=OUT/(month+'.json')
    try:
        return json.loads(f.read_text('utf-8'))['leagues']
    except (OSError,ValueError,KeyError,TypeError):
        return {}


def merge(tables,lg,rows):
    if rows is None:
        return
    # A truncated response must not erase previously verified final scores.
    ids={r['eventId'] for r in rows if r.get('completed')}
    if any(r.get('completed') and r['eventId'] not in ids for r in tables.get(lg,[])):
        return
    tables[lg]=rows


def ensure_history(now):
    """Only request missing league/month pairs. Backfill before the first decision."""
    OUT.mkdir(parents=True,exist_ok=True)
    months={shift(now.strftime('%Y%m'),-i):None for i in range(13)}
    jobs=[]
    for month in months:
        tables=months[month]=read_month(month)
        for slug,lg in LEAGUES.items():
            # Pre-existing autumn files did not distinguish NBA exhibition games.
            if lg not in tables or (lg=='NBA' and month[4:] in ('09','10')
                    and any('seasonType' not in g for g in tables[lg])):
                jobs.append((month,slug,lg))
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(fetch_month,*job) for job in jobs]
        changed=set()
        for (month,_,lg),future in zip(jobs,futures):
            rows=future.result()
            if rows is not None:
                merge(months[month],lg,rows)
                changed.add(month)
        for month in sorted(changed):
            save(month,dict(month=month,leagues=months[month]))
    print('History calendar:',len(jobs),'missing league months,',len(changed),'files refreshed')
    return [g for tables in months.values() for games in tables.values() for g in games]


def snapshot(month):
    tables=read_month(month)
    def read(it):
        slug,league=it
        return league,fetch_month(month,slug,league)
    with ThreadPoolExecutor(max_workers=3) as pool:
        for lg,rows in pool.map(read,LEAGUES.items()):
            merge(tables,lg,rows)
    if tables:
        save(month,dict(month=month,leagues=tables))
    print('Calendar',month,len(tables),'leagues',sum(map(len,tables.values())),'games')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--seed',action='store_true')
    parser.add_argument('--month',default='')
    arg=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    now=datetime.now(CN)
    month=now.strftime('%Y%m')
    if arg.month:
        requested=datetime.strptime(arg.month,'%Y%m').strftime('%Y%m')
        months=[shift(requested,-1),requested]
    elif arg.seed:
        months=[shift(month,i) for i in range(-12,8)]
    else:
        today=now.strftime('%Y-%m-%d')
        # The small live feed remains on its 20-minute schedule. Update other months daily.
        f=OUT/'index.json'
        info=json.loads(f.read_text('utf-8')) if f.exists() else {}
        months=[shift(month,i) for i in range(-1,3)] if info.get('updated')!=today else []
        months.extend(shift(month,i) for i in range(-12,8) if not (OUT/(shift(month,i)+'.json')).exists())
    for m in sorted(set(months)):
        snapshot(m)
    if months:
        files=sorted(p.stem for p in OUT.glob('??????.json') if p.stem.isdigit())
        updated=now.strftime('%Y-%m-%d')
        if arg.month and (OUT/'index.json').exists():
            updated=json.loads((OUT/'index.json').read_text('utf-8')).get('updated','')
        save('index',dict(updated=updated,months=files))


if __name__=='__main__':
    main()
