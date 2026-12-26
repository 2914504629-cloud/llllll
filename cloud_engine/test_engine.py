"""Offline unit checks for matching, grading and the published data schema."""
import unittest
from copy import deepcopy
from cloud_realtime_sniper import (TEAMS, canon_team, evolve, settle, scoreboard,
                                   calibrate, predictions, same, parse_official)


class Checks(unittest.TestCase):
    def setUp(self):
        self.g=dict(sport='BKT',eventId='NBA_001',homeKey='NYK',awayKey='SAS',
                    sh=100,sa=122,completed=True,matchYmd='2026-12-26')
        self.p=dict(sport='BKT',eventId='NBA_001',status='pending',line=3.5,pickSide='away',
                    predProb=.62,bucket='bkt_hdc')

    def test_aliases(self):
        self.assertEqual(len(TEAMS['BKT']),30)
        self.assertGreaterEqual(len(TEAMS['FTB']),90)
        for sp,labels in TEAMS.items():
            for key,aliases in labels.items():
                for name in [key,*aliases]:
                    self.assertEqual(canon_team(name,sp),key,name)

    def test_exact_date_or_id(self):
        self.assertTrue(same(self.p,self.g))
        self.assertFalse(same(dict(self.p,eventId='NBA_002'),self.g))
        r=dict(self.g,eventId='')
        self.assertTrue(same(r,self.g))
        self.assertFalse(same(dict(r,matchYmd='2026-12-27'),self.g))
        self.assertFalse(same(dict(r,awayKey='GSW'),self.g))

    def test_graded_score(self):
        p,g=self.p,self.g
        self.assertFalse(settle(p,dict(g,completed=False),''))
        self.assertTrue(settle(p,g,'stamp'))
        self.assertEqual((p['status'],p['finalScore']),('won','122:100'))
        self.assertFalse(settle(p,g,'later'))
        p=dict(p,sport='FTB',status='pending',line=-1,pickSide='draw')
        self.assertTrue(settle(p,dict(g,sport='FTB',sh=2,sa=1),'stamp'))
        self.assertEqual((p['status'],p['finalScore']),('won','2:1'))

    def test_score_integrity(self):
        e=dict(date='2026-12-26T16:15Z',id='01',competitions=[dict(competitors=[
            dict(homeAway='away',score='1',team={'displayName':'Arsenal'}),
            dict(homeAway='home',score='2',team={'displayName':'Chelsea'})])])
        for name,expected in [('STATUS_FINAL_PEN',False),('STATUS_FULL_TIME_AET',False),('STATUS_FULL_TIME',True)]:
            e['status']=dict(type=dict(completed=True,state='post',name=name))
            game=next(scoreboard([e],'英超'))
            self.assertEqual(game['completed'],expected)
            self.assertEqual(game['matchYmd'],'2026-12-27')

    def test_dual_learning(self):
        v={}
        self.assertTrue(evolve(v,self.g))
        before=deepcopy(v)
        self.assertFalse(evolve(v,self.g))
        self.assertEqual(v,before)
        normal={}
        evolve(normal,dict(self.g,sa=121))
        self.assertAlmostEqual(v['teamEloOffsets']['SAS']/normal['teamEloOffsets']['SAS'],.35,places=3)
        self.assertTrue(evolve(v,dict(self.g,sport='FTB',homeKey='ARS',awayKey='MCI',sh=1,sa=1)))
        self.assertEqual((v['xpCount'],v['ftbXpCount']),(1,1))
        self.assertNotIn('ARS',v['teamEloOffsets'])
        self.assertNotIn('SAS',v['ftbRatings'])

    def test_gates(self):
        for count,line in [(0,.045),(1,.045),(2,.060),(3,.085)]:
            g=calibrate([dict(self.p,status='lost') for _ in range(count)])
            self.assertEqual(g['bkt_hdc']['currentGate'],line)
            self.assertEqual(g['ftb_had']['currentGate'],.045)

    def test_official_to_journal(self):
        data={'value':{'matchInfoList':[{'subMatchList':[dict(matchNumStr='周五301',
            matchDate='2026-12-26',matchTime='01:30',awayTeamAbbName='马刺',homeTeamAbbName='尼克斯',
            mnl={'a':1.5,'h':3.2},poolList=[dict(poolCode='mnl',single=1)])]}]}}
        row=next(parse_official(data,'BKT'))
        self.assertEqual(row['singles'],['MNL'])
        g=dict(self.g,completed=False,phase='pre',time='12-26 01:30',spHome=1.8,spAway=2.1)
        ps=list(predictions(row,g,dict(dynamicGates=calibrate([])),'2026-12-25 18:00'))
        self.assertTrue(ps and ps[0]['pickSide']=='home')
        self.assertFalse(list(predictions(row,g,{},'2026-12-26 02:00')))


if __name__=='__main__':
    unittest.main()
