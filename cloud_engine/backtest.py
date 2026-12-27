"""Replay the outcome component only. Never reconstruct prices or bet returns."""
from collections import defaultdict
from datetime import date,datetime,timedelta
from itertools import groupby
from math import exp,erf,sqrt
from pathlib import Path
import argparse
import json

from form import FormBook,finals
from cloud_realtime_sniper import CN,ROOT


def result_probabilities(sport,h,a):
    if sport=='BKT':
        p=(1+erf((h-a)/(11.85*sqrt(2))))/2
        return [p,0.,1-p]
    def poisson(mu):
        p=[exp(-mu)]
        for i in range(1,8):
            p.append(p[-1]*mu/i)
        return p
    probs=[0.,0.,0.]
    rho=-.11
    low={(0,0):1-h*a*rho,(0,1):1+h*rho,(1,0):1+a*rho,(1,1):1-rho}
    for i,x in enumerate(poisson(h)):
        for j,y in enumerate(poisson(a)):
            probs[0 if i>j else 1 if i==j else 2]+=x*y*low.get((i,j),1.)
    return [p/sum(probs) for p in probs]


def replay(archive,start,end):
    book=FormBook()
    stats=defaultdict(lambda:dict(total=0,evaluated=0,venue=[0.,0.,0.],form=[0.,0.,0.]))
    for day,chunk in groupby(finals(archive),key=lambda r:r[2]):
        if day>=end:
            break
        chunk=list(chunk)
        if day>=start:
            for sp,lg,_,h,a,x,y in chunk:
                dest=stats[sp]
                dest['total']+=1
                p=book.profile(sp,lg,h,a,day)
                if p.get('issue'):
                    continue
                dest['evaluated']+=1
                outcome=0 if x>y else 1 if x==y else 2
                for label,k in [('venue','base'),('form','mean')]:
                    u,v=p[k+'Home'],p[k+'Away']
                    probs=result_probabilities(sp,u,v)
                    dest[label][0]+=float(probs.index(max(probs))==outcome)
                    dest[label][1]+=sum((prob-(i==outcome))**2 for i,prob in enumerate(probs))
                    dest[label][2]+=abs(u-v-x+y)
        for row in chunk:
            book.add(row)
    for dest in stats.values():
        for label in ('venue','form'):
            n=dest['evaluated']
            dest[label]=dict(zip(('accuracy','brier','marginMAE'),
                                 [round(x/n,5) if n else None for x in dest[label]]))
    return dict(start=str(start),exclusiveEnd=str(end),bySport=stats)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--end',type=date.fromisoformat,default=datetime.now(CN).date())
    cli.add_argument('--days',type=int,default=90)
    cli.add_argument('--calendar',type=Path,default=ROOT/'docs/calendar')
    args=cli.parse_args()
    games=[g for f in args.calendar.glob('??????.json')
           for rows in json.loads(f.read_text('utf8'))['leagues'].values() for g in rows]
    print(json.dumps(replay(games,args.end-timedelta(days=args.days),args.end),indent=2))
