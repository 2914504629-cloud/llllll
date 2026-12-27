"""Deterministic offline checks. Only archived prices and outcomes are used."""
from datetime import date,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from copy import deepcopy

import settlements
from form import FormBook
from history_store import STORE,read,SOURCES
from market_backtest import before_close,as_of,category,implied,metrics,reference_gap,payout_prices
from observations import capture,OUT,read as changes,stats,week
from replay_policy import choose,read_scales,MODEL,SCALES


class ReplayChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples={}
        for f in sorted((STORE/'days').glob('*.json'),reverse=True):
            for sport,items in read(f).items():
                for item in items:
                    if (not item['conflict'] and before_close(item) and
                            set(SOURCES[sport]).issubset(item['verifiedPools'])):
                        cls.samples.setdefault(sport,item)
            if len(cls.samples)==2:
                break

    def test_cutoff_and_market_completeness(self):
        self.assertEqual(set(self.samples),set(SOURCES))
        for sp,x in self.samples.items():
            self.assertEqual(category(x,True,True),'strict')
            self.assertNotEqual(category(dict(x,conflict=True),True,True),'strict')
            self.assertNotEqual(category(dict(x,pools=x['pools'][:-1]),True,True),'strict')
            self.assertNotEqual(category(dict(x,verifiedBy=x['quoteSource']),True,True),'strict')
            self.assertNotEqual(category(x,True,None),'strict')
            late=deepcopy(x)
            if sp=='FTB':
                late['hadAt']=late['saleEnd']
            else:
                late['quoteTimes']['MNL']=late['saleEnd']
            self.assertFalse(before_close(late))
            self.assertNotEqual(category(late,True,True),'strict')

    def test_result_book_separate_from_prices(self):
        count=0
        for f in settlements.BOOK.glob('*.json'):
            for day,sports in read(f).items():
                for sport,table in sports.items():
                    self.assertEqual(settlements.url(date.fromisoformat(day),sport),table['source'])
                    for code,r in table['results'].items():
                        self.assertGreaterEqual(r['matchYmd'],day)
                        self.assertEqual(code[1],'一二三四五六日'[date.fromisoformat(day).weekday()])
                        self.assertEqual(r['time'][:5],r['matchYmd'][5:])
                        self.assertNotIn('sp',r)
                        self.assertTrue(all(type(r[k]) is int for k in ('sh','sa')))
                        count+=1
        self.assertGreater(count,0)

    def test_no_future_in_model_inputs(self):
        x=self.samples['BKT']
        g=dict(x,eventId='identity')
        day=date.fromisoformat(x['saleYmd'])
        book=FormBook()
        f=lambda:as_of(x,g,{'close':{},'result':'withheld'},book,day)
        case=f()
        for k in ['sh','sa','audit','terminalSP','closed','result','close','dividend','otherSP']:
            self.assertNotIn(k,case['quote'])
            self.assertNotIn(k,case['game'])
        for offset in range(3):
            book.add(('BKT',g['league'],day+timedelta(days=offset),g['homeKey'],g['awayKey'],g['sh'],g['sa']))
        self.assertEqual(case,f())

    def test_reference_never_replaces_a_price(self):
        x=self.samples['BKT']
        ref=next(r['open'] for k,r in read(STORE/'refs.json').items() if 'open' in r and k.startswith('NBA_'))
        rate,ps=implied([x['spHome'],x['spAway']])
        self.assertAlmostEqual(sum(ps),1)
        g={'eventId':'id'}
        self.assertIsNone(reference_gap(x,g,ref,[rate]*10))
        gap=reference_gap(dict(x,pools=[]),g,ref,[rate]*10)
        self.assertTrue(gap['referenceOnly'])
        self.assertAlmostEqual(1/sum(1/p for p in gap['indicative']),rate,places=3)
        self.assertNotIn('spHome',gap)
        self.assertIsNone(implied([0,1]))
        for item in read(STORE/'reference_only.json')['rows']:
            self.assertGreater(min(item['indicative']),1)
            self.assertAlmostEqual(implied(item['indicative'])[0],item['payout'],places=4)
        self.assertIsNone(payout_prices([1.,0.],rate))

    def test_immutable_quote_and_score_join(self):
        event=read(OUT/'results.json')
        snapshot=next(r for f in sorted(OUT.glob('*.jsonl')) for r in changes(f)
                      if (r.get('game') or {}).get('eventId') in event)
        q=snapshot['quote']
        game=snapshot['game']
        key=game['eventId']
        feed=dict(marketSchedule=[snapshot['listing']] if snapshot['listing'] else [],games=[game],
                  sportteryFootball=[q] if q['sport']=='FTB' else [],sportteryBasketball=[q] if q['sport']=='BKT' else [])
        with TemporaryDirectory() as directory:
            where=Path(directory)
            self.assertEqual(capture([feed],where),1)
            price=where/(q['saleYmd']+'.jsonl')
            original=price.read_bytes()
            feed.update(completedScores=[dict(event[key],phase='post',completed=True,eventId=key)])
            self.assertEqual(capture([feed],where),0)
            self.assertEqual(read(where/'results.json')[key],event[key])
            self.assertEqual(price.read_bytes(),original)
            for row in feed['sportteryFootball']+feed['sportteryBasketball']:
                row.update(fetchedAt=row['saleEnd'])
            self.assertEqual(capture([feed],where),0)

    def test_week_excludes_unsettled_and_does_not_prune_journal(self):
        journal=read(STORE.parent/'memory_vault.json')['predictionJournal']
        item=next(p for p in journal if p['status'] in ('won','lost'))
        day=date.fromisoformat(item['lockedDate'][:10])
        rows=[item,dict(item,status='pending')]
        self.assertEqual(stats(rows)['settled'],1)
        self.assertEqual(week(rows,day+timedelta(days=6))['stats']['total'],2)
        self.assertEqual(week(rows,day+timedelta(days=7))['stats']['total'],0)
        self.assertEqual(len(rows),2)
        for k in ('hitRate','roi'):
            self.assertIsNone(metrics([])[k])

    def test_policy_rejects_deterioration_and_stale_evidence(self):
        def part():
            return dict(evaluated=75,brier=.55,accuracy=.51,settled=12,hitRate=.5,roi=0.)
        parts={s:{k:part() for k in ('train','validation','test')} for s in SCALES}
        for m in parts[.5].values():
            m.update(brier=.52,hitRate=.6,roi=.05)
        self.assertEqual(choose(parts)[0],.5)
        today=date(2026,12,26)
        with TemporaryDirectory() as directory:
            path=Path(directory)/'policy.json'
            entry=dict(selected=.5,segments=parts)
            path.write_text(json.dumps(dict(FTB=entry,BKT=entry,model=MODEL,asOf=str(today))),'utf8')
            self.assertEqual(read_scales(path,today)['FTB'],.5)
            self.assertEqual(read_scales(path,today+timedelta(days=8))['FTB'],1)
        parts[.5]['test']['roi']=0
        self.assertEqual(choose(parts)[0],1.)
        parts[.5]['test'].update(roi=.1,settled=9)
        self.assertEqual(choose(parts)[0],1.)
