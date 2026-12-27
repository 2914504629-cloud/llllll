"""Conservative evidence gates shared by offline walk-forward and live collection."""
from datetime import date,timedelta
from pathlib import Path
import json

SCALES=(1.,.5,1.5)
MODEL='joint-1'


def compare(a,b,min_games=20,min_picks=10):
    if min(a['evaluated'],b['evaluated'])<min_games or min(a['settled'],b['settled'])<min_picks:
        return '样本不足'
    if (a['evaluated']!=b['evaluated'] or b['settled']<.8*a['settled'] or
            b['brier']>=a['brier']-.001 or b['accuracy']<a['accuracy'] or
            b['hitRate']<=a['hitRate'] or b['roi']<=a['roi']):
        return '未同时改善概率误差、命中率和收益率'
    return ''


def choose(parts):
    """Select on training only. Never tune on validation or on the last holdout."""
    baseline=parts[1.]
    choice=min(SCALES,key=lambda k:parts[k]['train']['brier'] if parts[k]['train']['brier'] is not None else 99)
    if baseline['train']['evaluated']<50:
        return 1.,'训练样本不足'
    if choice==1.:
        return 1.,'原参数训练期误差最小'
    for stage,caption in [('validation','验证期'),('test','留出期')]:
        reason=compare(baseline[stage],parts[choice][stage])
        if reason:
            return 1.,caption+reason
    return choice,'两段样本外均改善'


def read_scales(path,today):
    default={'FTB':1.,'BKT':1.}
    try:
        doc=json.loads(Path(path).read_text('utf8'))
        if doc['model']!=MODEL or not today-timedelta(days=7)<=date.fromisoformat(doc['asOf'])<=today:
            return default
        out={}
        for sport in default:
            entry=doc[sport]
            scale,why=choose({float(k):v for k,v in entry['segments'].items()})
            out[sport]=scale if scale==entry['selected'] else 1.
        return out
    except (ValueError,KeyError,TypeError,OSError,AttributeError):
        return default
