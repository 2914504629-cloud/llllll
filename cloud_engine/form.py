"""As-of league form. No cached prices, personal tickets or XP in this data path."""
from collections import defaultdict
from datetime import date, timedelta
from math import exp, log

MIN_GAMES = 5
WINDOW = 365
STALE = 90


def clamp(x, bound):
    return max(-bound, min(bound, x))


def eligible(g):
    if g.get('completed') is not True or g.get('phase') != 'post':
        return False
    if not all(g.get(k) for k in ('eventId','league','matchYmd','homeKey','awayKey')):
        return False
    if g['homeKey']==g['awayKey'] or any(type(g.get(k)) is not int for k in ('sh','sa')):
        return False
    lo,hi=sorted([g['sa'],g['sh']])
    if g.get('sport')=='FTB':
        return g['league']!='NBA' and 0<=lo<=hi<=30
    if g.get('sport')!='BKT' or g['league']!='NBA' or not 0<lo<hi<300:
        return False
    # Old calendars omitted the type. Never guess during preseason.
    if g.get('seasonType') not in (None,2,3) or (
            not g.get('seasonType') and g['matchYmd'][5:7] in ('09','10')):
        return False
    return all(len(g[k])==3 and g[k].isascii() and g[k].isalpha() for k in ('homeKey','awayKey'))


def archived_team(league,key):
    # Older ESPN files fell back to the ambiguous MON abbreviation in Serie A.
    return {('意甲','MON'):'MONZA',('法甲','LEHAVREAC'):'HAV'}.get((league,key),key)


def finals(rows):
    """Discard disputed finals, including the same fixture under two event IDs."""
    ids,fixtures={},{}
    bad=set()
    for g in rows:
        if not eligible(g):
            continue
        try:
            day=date.fromisoformat(g['matchYmd'])
        except (TypeError,ValueError):
            continue
        fixture=(g['sport'],g['league'],day,archived_team(g['league'],g['homeKey']),
                 archived_team(g['league'],g['awayKey']))
        key=(g['sport'],g['eventId'])
        old=ids.setdefault(key,fixture)
        if old!=fixture:
            bad.update([old,fixture])
        result=(g['sh'],g['sa'])
        if fixtures.setdefault(fixture,result)!=result:
            bad.add(fixture)
    return sorted([(*k,*v) for k,v in fixtures.items() if k not in bad],key=lambda r:r[2])


def record(rows):
    n=len(rows)
    w=sum(r[2]>r[3] for r in rows)
    d=sum(r[2]==r[3] for r in rows)
    return dict(n=n,w=w,d=d,l=n-w-d)


def weight(ft,diff):
    return 1 if ft or abs(diff)<22 else .35


class FormBook:
    def __init__(self):
        self.teams=defaultdict(list)
        self.leagues=defaultdict(list)

    def add(self,row):
        sp,league,day,h,a,sh,sa=row
        self.teams[sp,league,h].append((day,a,sh,sa,True))
        self.teams[sp,league,a].append((day,h,sa,sh,False))
        self.leagues[sp,league].append((day,sh,sa))

    def profile(self,sp,league,h,a,cutoff):
        """Dates are Beijing dates. Entire cutoff day is held out, even in replays."""
        start=cutoff-timedelta(days=WINDOW)
        ft=sp=='FTB'
        def before(rows):
            return [r for r in reversed(rows) if start<=r[0]<cutoff]
        home,away=[before(self.teams[sp,league,k]) for k in (h,a)]
        meets=[r for r in home if r[1]==a]
        games=before(self.leagues[sp,league])
        def summary(rows):
            return dict(**record(rows),recent=record(rows[:5]),latest=str(rows[0][0]) if rows else '')
        result=dict(source='ESPN',league=league,homeKey=h,awayKey=a,before=str(cutoff),
                    home=summary(home),away=summary(away),h2h=record(meets))
        if min(len(home),len(away))<MIN_GAMES or len(games)<20:
            result['issue']='双方历史数据不足（各需至少5场且联赛至少20场）'
            return result
        if any((cutoff-r[0][0]).days>STALE for r in (home,away)):
            result['issue']='近期完赛数据不足'
            return result

        # Estimate league and venue baselines, with a small prior for short seasons.
        prior=(1.49,1.18) if ft else (114,112)
        weights=[weight(ft,x-y) for _,x,y in games]
        base=[(20*prior[k]+sum(w*r[k+1] for w,r in zip(weights,games)))/(20+sum(weights)) for k in (0,1)]
        def residuals(rows):
            # Exponential form weights, shrunk to league means. Long breaks reduce certainty.
            off=defense=0.
            mass=7 if ft else 10
            for i,(day,_,x,y,at_home) in enumerate(rows[:24 if ft else 40]):
                w=weight(ft,x-y)*exp(-log(2)*(i/(10 if ft else 15)+(cutoff-day).days/180))
                bx,by=base if at_home else reversed(base)
                off+=w*clamp(x-bx,3 if ft else 26)
                defense+=w*clamp(y-by,3 if ft else 26)
                mass+=w
            return off/mass,defense/mass
        ho,hd=residuals(home)
        ao,ad=residuals(away)
        # Shrink the residual of direct meetings, viewed from today's home side.
        # No meeting is neutral. A single game must not dominate recent form.
        shift=0.
        for _,_,x,y,at_home in meets[:5]:
            venue=(base[0]-base[1])*(1 if at_home else -1)
            shift+=weight(ft,x-y)*clamp(x-y-venue-(ho+ad-ao-hd),2 if ft else 12)
        shift=clamp(shift/(20+min(len(meets),5)),.10 if ft else 1)
        if ft:
            muH=max(.38,min(3.4,base[0]+ho+ad+shift/2))
            muA=max(.38,min(3.4,base[1]+ao+hd-shift/2))
        else:
            muH=base[0]+clamp(ho+ad+shift/2,12)
            muA=base[1]+clamp(ao+hd-shift/2,12)
        result.update(meanHome=round(muH,4),meanAway=round(muA,4),
                      baseHome=round(base[0],4),baseAway=round(base[1],4))
        return result


def build_profiles(quotes,games,archive,today):
    book=FormBook()
    rows=finals(archive)
    for row in rows:
        book.add(row)
    indexed=defaultdict(list)
    def key(g):
        return tuple(g.get(k) for k in ('sport','matchYmd','time','homeKey','awayKey'))
    for g in games:
        indexed[key(g)].append(g)
    output=[]
    for x in quotes:
        match=indexed[key(x)]
        if len(match)!=1 or not match[0].get('league'):
            output.append(None)
            continue
        cutoff=min(today,date.fromisoformat(x['matchYmd']))
        item=book.profile(x['sport'],match[0]['league'],x['homeKey'],x['awayKey'],cutoff)
        item['eventId']=match[0]['eventId']
        output.append(item)
    print('History:',len(rows),'unique league finals,',sum(bool(p and not p.get('issue')) for p in output),
          'fixtures with two usable team histories')
    return output
