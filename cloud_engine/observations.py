"""Compact, append-only public snapshots. These are never fed back into the live market."""
from datetime import datetime,timedelta
import json
from pathlib import Path
import re

from odds import CN

OUT=Path(__file__).resolve().parent/'observed'


def rows(feed):
    board={(g['sport'],g['saleYmd'],g['code']):g for g in feed.get('marketSchedule',[])}
    games={(g['sport'],g['matchYmd'],g['time'],g['homeKey'],g['awayKey']):g for g in feed.get('games',[])}
    for group in ('sportteryFootball','sportteryBasketball'):
        for x in feed.get(group,[]):
            try:
                sale=x['saleYmd']
                ts=datetime.fromisoformat(x['fetchedAt'])
                kickoff=datetime.fromisoformat(x['matchYmd']+'T'+x['time'][-5:]).replace(tzinfo=CN)
                if (not re.fullmatch(r'\d{4}-\d{2}-\d{2}',sale) or x.get('closed') or
                        not ts<datetime.fromisoformat(x['saleEnd'])<=kickoff or
                        not ts<datetime.fromisoformat(x['expiresAt']) or not x['quoteSource']):
                    continue
                listed=board.get((x['sport'],sale,x['code']))
                key=tuple(x[k] for k in ('sport','matchYmd','time','homeKey','awayKey'))
                g=games.get(key)
                if g and (g.get('phase')!='pre' or g.get('completed')):
                    continue
            except (KeyError,TypeError,ValueError):
                continue
            quote={k:v for k,v in x.items() if k!='analysis'}
            audit=x.get('analysis') or {}
            yield dict(quote=quote,game=g,listing=listed,version=feed.get('decisionVersion'),
                       decision={k:audit[k] for k in ('inputs','score','reason','pick','rule','sp','gate','ev','prob') if k in audit})


def read(path):
    if path.is_file():
        for line in path.read_text('utf8').splitlines():
            if line:
                yield json.loads(line)


def capture(feeds,out=OUT):
    """Save every price/reference/decision change, not repeated identical polls."""
    out.mkdir(exist_ok=True,parents=True)
    latest={}
    results=out/'results.json'
    settled=json.loads(results.read_text('utf8')) if results.exists() else {}
    finals={}
    count=0
    def key_sig(row):
        q=row['quote']
        key=tuple(q[k] for k in ('sport','saleYmd','code'))
        sig={**row,'quote':{k:v for k,v in q.items() if k not in ('fetchedAt','expiresAt')}}
        return key,(q['fetchedAt'],sig)
    for feed in feeds:
        for g in feed.get('completedScores',[]):
            if g.get('completed') and g.get('phase')=='post' and g.get('eventId') and all(
                    type(g.get(k)) is int and g[k]>=0 for k in ('sh','sa')):
                finals[g['eventId']]=g
        for row in rows(feed):
            q=row['quote']
            path=out/(q['saleYmd']+'.jsonl')
            if path not in latest:
                latest[path]=dict(key_sig(r) for r in read(path))
            k,(stamp,sig)=key_sig(row)
            prev=latest[path].get(k)
            if prev and (prev[0]>=stamp or prev[1]==sig):
                continue
            latest[path][k]=(stamp,sig)
            with path.open('a',encoding='utf8',newline='\n') as f:
                f.write(json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
            count+=1
    # Results are a separate join. A later correction cannot rewrite a price.
    old=len(settled)
    days={str(datetime.fromisoformat(g['matchYmd']).date()-timedelta(days=i)) for i in range(4) for g in finals.values()}
    for path in out.glob('????-??-??.jsonl'):
        if path.stem not in days:
            continue
        for item in read(path):
            snap=item.get('game') or {}
            event=snap.get('eventId')
            g=finals.get(event)
            names=('sport','matchYmd','homeKey','awayKey','time','league')
            if g and event not in settled and all(snap.get(k)==g.get(k) for k in names):
                settled[event]={k:g[k] for k in (*names,'sh','sa')}
    if len(settled)!=old:
        results.write_bytes((json.dumps(settled,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode())
    print('Observed pregame changes archived:',count,'settled:',len(settled))
    return count


def stats(rows):
    graded=[r for r in rows if r['status'] in ('won','lost') and r.get('sp',0)>1]
    n=len(graded)
    won=sum(r['status']=='won' for r in graded)
    profit=round(sum(r['sp'] if r['status']=='won' else 0 for r in graded)-n,5)
    return dict(total=len(rows),settled=n,won=won,lost=n-won,pending=sum(r['status']=='pending' for r in rows),
                profit=profit if n else None,hitRate=round(won/n,6) if n else None,roi=round(profit/n,6) if n else None)


def week(journal,today):
    first=str(today-timedelta(days=6))
    rows=[p for p in journal if first<=p['lockedDate'][:10]<=str(today)]
    return dict(start=first,end=str(today),days=7,rows=rows,stats=stats(rows),
                sports={sp:stats([r for r in rows if r['sport']==sp]) for sp in ('FTB','BKT')})
