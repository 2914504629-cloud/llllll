"""Offline unit checks for matching, grading and the published data schema."""
import unittest
from test_replay import ReplayChecks
import subprocess
import requests
from pathlib import Path
from copy import deepcopy
from datetime import datetime,timedelta
from bs4 import BeautifulSoup
from form import FormBook,finals,weight,build_profiles
from league_form import detail,standings
from calendar_cache import merge
import json
from unittest.mock import patch, Mock
from odds import CN, FIVE, BAO, PRIMARY, download, resolve
from fixture_board import parse_board, reconcile_board
from cloud_realtime_sniper import (TEAMS, canon_team, evolve, settle, scoreboard,
                                   calibrate, predictions, same, parse_official, same_odds, snapshot_age, collect_odds,
                                   still_current, evaluate_quotes)


class Checks(unittest.TestCase):
    def setUp(self):
        self.g=dict(sport='BKT',eventId='NBA_001',homeKey='NYK',awayKey='SAS',
                    sh=100,sa=122,completed=True,matchYmd='2026-12-26')
        self.p=dict(sport='BKT',eventId='NBA_001',status='pending',line=3.5,pickSide='away',
                    predProb=.62,bucket='bkt_hdc')

    def test_aliases(self):
        self.assertGreaterEqual(len(TEAMS['BKT']),30)
        self.assertEqual(canon_team('阿马多拉之星','FTB'),canon_team('Estrela','FTB'))
        self.assertNotEqual(canon_team('Maritimo','FTB'),canon_team('马赛','FTB'))
        self.assertEqual(canon_team('尤文图特'),canon_team('约文图特'))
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
        self.assertFalse(list(predictions(row,g,{},'2026-12-25 18:00')))
        # A price-only row cannot enter the journal. Complete, same-game evidence can.
        row.update(quoteSource=PRIMARY,saleYmd='2026-12-25',time=g['time'],
                   fetchedAt='2026-12-25T18:00:00+08:00',expiresAt='2026-12-25T19:00:00+08:00',
                   saleEnd='2026-12-25T23:00:00+08:00',pools=['MNL','HDC','HILO'],
                   spHome=1.75,spAway=2.11,spHdcLine=-7.5,spHdcHome=1.7,spHdcAway=1.7,
                   spTotLine=220.5,spOver=1.7,spUnder=1.7)
        g.update(league='NBA',spHome=1.31,spAway=3.55,sharpHdcLine=-7.5,sharpTotLine=220.5)
        now=datetime(2026,12,25,18,tzinfo=CN)
        rows=[dict(g,eventId='NBA_'+str(i),phase='post',completed=True,sh=114,sa=108,
                   matchYmd=str(now.date()-timedelta(days=i+1))) for i in range(24)]
        profiles=build_profiles([row],[g],rows,now.date())
        evaluate_quotes([row],[g],[dict(row,state='priced')],{},now,profiles)
        ps=list(predictions(row,g,{},'2026-12-25 18:00'))
        self.assertEqual(len(ps),1)
        self.assertEqual(ps[0]['pickSide'],'home')
        self.assertGreater(ps[0]['projection'][1],ps[0]['projection'][0])
        wrong=dict(row,analysis=dict(row['analysis'],score=ps[0]['projection'][::-1]))
        self.assertFalse(list(predictions(wrong,g,{},'2026-12-25 18:00')))
        self.assertFalse(list(predictions(row,g,{},'2026-12-25 19:01')))
        self.assertFalse(list(predictions(row,g,{},'2026-12-26 02:00')))

    def test_shared_decision_model(self):
        folder=Path(__file__).resolve().parent
        source=(folder/'decision.cjs').read_text('utf8')
        shared=source[source.index('  // BEGIN SHARED MODEL'):source.index('  // END SHARED MODEL')]
        for page in ('index','basketball','football'):
            html=(folder.parent/'docs'/(page+'.html')).read_text('utf8')
            self.assertEqual(html.count(shared),1,page)
            self.assertEqual(json.loads(html.split('  const TEAM_DICT=')[1].split(';',1)[0]),TEAMS)
            self.assertIn('cf.decisionVersion===2',html)
        subprocess.run(['node',str(folder/'test_decision.cjs')],check=True,timeout=20)

    def test_total_and_margin_settlement(self):
        for rule,side,line,margin,expected in [
            ('BKT_TOT','over',212.5,'','won'),('BKT_TOT','under',212.5,'','lost'),
            ('BKT_WNM','away',0,'A21_25','won'),('BKT_WNM','away',0,'A26P','lost')]:
            p=dict(self.p,ruleKind=rule,pickSide=side,line=line,margin=margin)
            self.assertTrue(settle(p,self.g,'test'))
            self.assertEqual(p['status'],expected)


class MarketChecks(unittest.TestCase):
    now = datetime(2026,12,27,4,tzinfo=CN)
    football = """<tr class="bet-tb-tr" data-id="78" data-matchnum="周日005"
        data-processdate="2026-12-27" data-matchdate="2026-12-28" data-matchtime="00:30"
        data-buyendtime="2026-12-27 23:00:00" data-isactive="1" data-isend="0"
        data-homesxname="曼联" data-awaysxname="诺丁汉" data-simpleleague="英超"
        data-rangqiu="-2" data-subactive="nspfdg:1,nspfgg:1,spfdg:0,spfgg:1">
        <p class="betbtn" data-type="nspf" data-value="1" data-sp="3.35"></p>
        <p class="betbtn" data-type="nspf" data-value="3" data-sp="1.91"></p>
        <p class="betbtn" data-type="nspf" data-value="0" data-sp="3.15"></p>
        <p class="betbtn" data-type="spf" data-value="3" data-sp="3.75"></p>
        <p class="betbtn" data-type="spf" data-value="1" data-sp="3.70"></p>
        <p class="betbtn" data-type="spf" data-value="0" data-sp="1.66"></p></tr>"""
    basketball = """<tr id="tr_80" mk="20261226-309" end="true" endtime="12-26 22:36" rq="-5.5" s="0">
        <td class="show"><span>周六</span><p>309</p></td><td class="ls">美职篮</td>
        <td class="team"><a class="guest">黄蜂</a><a class="home">老鹰</a></td>
        <td><span class="b_time" title="比赛开始时间：12-27 04:30"></span><span class="dxf">216.5</span>
        <li class="p" id="sf_80_1"><span>1.19</span></li><li class="p" id="sf_80_0"><span>2.95</span></li>
        <li class="p" id="rfsf_80_0"><span>1.65</span></li><li class="p" id="rfsf_80_1"><span>1.75</span></li>
        <li class="p" id="dxf_80_0"><span>1.66</span></li><li class="p" id="dxf_80_1"><span>1.74</span></li></td></tr>"""

    def read(self, html, provider=FIVE, headers=None):
        response=Mock(status_code=200, headers=headers or {}, content=html.encode('gb18030' if provider==FIVE else 'utf8'))
        with patch('odds.requests.get',return_value=response):
            return download(provider,'FTB' if provider==FIVE else 'BKT',self.now,canon_team)

    def test_football_pool_order(self):
        _,rows=self.read(self.football)
        row=rows['2026-12-27','周日005']
        self.assertEqual((row['homeKey'],row['awayKey'],row['matchYmd']),('MUN','NFO','2026-12-28'))
        self.assertEqual((row['spH'],row['spD'],row['spA'],row['rqLine']),(1.91,3.35,3.15,-2))
        self.assertEqual(row['spHhad'],[3.75,3.7,1.66])
        self.assertEqual(row['singles'],['HAD'])
        self.assertFalse(row['closed'])

    def test_basketball_order_and_close(self):
        _,rows=self.read(self.basketball,BAO)
        r=rows['2026-12-26','周六309']
        self.assertEqual((r['awayKey'],r['homeKey'],r['spAway'],r['spHome']),('CHA','ATL',2.95,1.19))
        self.assertEqual((r['spHdcLine'],r['spHdcAway'],r['spHdcHome']),(-5.5,1.65,1.75))
        self.assertEqual((r['spTotLine'],r['spOver'],r['spUnder']),(216.5,1.66,1.74))
        self.assertTrue(r['closed'])
        self.assertEqual(r['singles'],[])
        self.assertFalse(list(predictions(r,{'phase':'pre'}, {},'')))

    def test_missing_pool_expiry_wrong_date(self):
        _,rows=self.read(self.football.replace('1.91','--'))
        row=next(iter(rows.values()))
        self.assertEqual((row['pools'],row['spD'],row['singles']),(['HHAD'],0,[]))
        g=dict(phase='pre',matchYmd=row['matchYmd'],time=row['time'])
        self.assertFalse(list(predictions(row,g,{},'2026-12-27 14:00')))
        self.assertFalse(self.read(self.football.replace('周日','周三'))[1])
        self.assertFalse(self.read(self.basketball.replace('04:30','03:30'),BAO)[1])
        self.assertFalse(self.read(self.football+self.football.replace('1.91','1.92'))[1])
        self.assertFalse(self.read(self.football,headers={'Age':'3600'})[1])

    def test_567_failover_and_recovery(self):
        result=self.read(self.football)
        def try_source(provider,*_):
            return result if provider==FIVE else ('HTTP 503',{})
        with patch('odds.download',side_effect=try_source):
            rows,info=resolve('FTB',[],'HTTP 567',self.now,canon_team)
        self.assertEqual((info['primary'],rows[0]['quoteSource']),('HTTP 567',FIVE))
        with patch('odds.download') as fetch:
            rows,info=resolve('FTB',rows,'ok',self.now,canon_team)
            fetch.assert_not_called()
        self.assertEqual(rows[0]['quoteSource'],PRIMARY)
        with patch('odds.download',return_value=('no rows',{})):
            self.assertEqual(resolve('FTB',[],'HTTP 567',self.now,canon_team)[0],[])

    def test_mirror_timeout_retry_is_bounded(self):
        page=Mock(status_code=200,headers={},content=self.football.encode('gb18030'))
        with patch('odds.requests.get',side_effect=[requests.Timeout(),page]) as fetch:
            status,rows=download(FIVE,'FTB',self.now,canon_team)
        self.assertEqual((status,len(rows),fetch.call_count),('ok',1,2))
        with patch('odds.requests.get',side_effect=requests.Timeout()) as fetch:
            self.assertFalse(download(FIVE,'FTB',self.now,canon_team)[1])
        self.assertEqual(fetch.call_count,2)
        with patch('odds.requests.get',return_value=Mock(status_code=567)) as fetch:
            self.assertEqual(download(FIVE,'FTB',self.now,canon_team)[0],'HTTP 567')
        fetch.assert_called_once()

    def test_partial_primary_overnight(self):
        yesterday=dict(matchNumStr='周六315',matchDate='2026-12-27',matchTime='11:30',
                       homeTeamAbbName='快船',awayTeamAbbName='灰熊',mnl={'a':1.12,'h':3.50})
        payload={'value':{'matchInfoList':[{'subMatchList':[yesterday]}]}}
        today=dict(sport='BKT',code='周日315',saleYmd='2026-12-27',matchYmd='2026-12-28',
                   home='火箭',away='雷霆',homeKey='HOU',awayKey='OKC',time='12-28 04:30',
                   league='NBA',scheduled=True,closed=False,quoteSource=FIVE,pools=['MNL'],
                   spAway=1.8,spHome=1.9,saleEnd='2026-12-27T22:00:00+08:00')
        fixtures=Mock()
        fixtures.result.return_value={('BKT',self.now.date()):('ok',[today])}
        extra={('2026-12-27','周日315'):today,
               ('2026-12-26','周六315'):dict(today,code='周六315',spHome=2),
               ('2026-12-27','周日316'):dict(today,code='周日316')}
        def fake_api(url):
            return ('ok',payload) if 'basketball/' in url else ('HTTP 567',{})
        def fake_download(provider,sp,*args):
            return ('ok',deepcopy(extra)) if sp=='BKT' else ('empty',{})
        with patch('cloud_realtime_sniper.get',side_effect=fake_api),patch('odds.download',side_effect=fake_download):
            prices,meta,_=collect_odds(self.now,fixtures)
        prev,new=prices['basketball']
        self.assertEqual((prev['quoteSource'],prev['spHome'],prev['saleYmd']),(PRIMARY,3.50,'2026-12-26'))
        self.assertEqual((new['code'],new['saleYmd'],new['matchYmd']),('周日315','2026-12-27','2026-12-28'))
        self.assertTrue(new['conflict'] and new['unconfirmedByPrimary'])
        self.assertEqual(meta['basketball']['conflicts'],1)
        self.assertFalse(list(predictions(new,{'phase':'pre'}, {},'')))

    def test_unpriced_official_stop_is_not_reopened(self):
        key=('2026-12-27','周日005')
        result=self.read(self.football)
        stopped=dict(result[1][key],closed=True,spH=0,spHhad=[],otherSP={})
        with patch('odds.download',return_value=result):
            rows,meta=resolve('FTB',[stopped],'ok',self.now,canon_team,{key})
        self.assertFalse(rows)
        board={('FTB',self.now.date()):('ok',[dict(stopped,scheduled=True)])}
        schedule=reconcile_board(board,dict(football=[],basketball=[]),dict(football=meta,basketball={}),self.now)
        self.assertEqual(schedule[0]['state'],'closed')
        self.assertFalse(meta['bySaleDate'][key[0]]['missing'])

    def test_cross_check(self):
        first=self.read(self.football)
        for value,expected in [('1.91',0),('1.92',1)]:
            second=self.read(self.football.replace('1.91',value))
            with patch('odds.download',side_effect=lambda name,*args:first if name==FIVE else second):
                rows,info=resolve('FTB',[],'empty',self.now,canon_team)
            self.assertEqual((info['checked'],info['conflicts']),(1-expected,expected))
            if expected:
                self.assertEqual(rows[0]['conflictPools'],['HAD'])
                self.assertEqual(rows[0]['conflictValues'],{'spH':1.92})
                self.assertFalse(list(predictions(rows[0],{'phase':'pre'}, {},'')))

    def test_interim_check(self):
        data={'updated_at':'2026-12-26T19:50:00Z','oddsSources':{},'sportteryFootball':[
            dict(spH=1.91,closed=False,fetchedAt='old',expiresAt='end')],'sportteryBasketball':[]}
        current=dict(football=[dict(spH=1.91,closed=False,fetchedAt='new')],basketball=[])
        self.assertEqual(snapshot_age(data,self.now),600)
        self.assertEqual(snapshot_age({},self.now),float('inf'))
        self.assertTrue(same_odds(data,current,{}))
        for change in (dict(spH=1.92),dict(closed=True)):
            self.assertFalse(same_odds(data,dict(current,football=[dict(current['football'][0],**change)]),{}))
        self.assertFalse(same_odds(data,dict(current,football=[]),{}))

    def test_kickoff_prevents_skip(self):
        row=dict(matchYmd='2026-12-27',time='12-27 04:01',saleEnd='2026-12-27T04:01:00+08:00')
        data=dict(sources=dict(football='ok',basketball='ok'),sportteryFootball=[row],sportteryBasketball=[row])
        self.assertTrue(still_current(data,self.now))
        self.assertFalse(still_current(data,self.now.replace(minute=1)))
        row['saleEnd']='2026-12-27T03:59:00+08:00'
        self.assertFalse(still_current(data,self.now))

    def test_independent_sources(self):
        ft=self.read(self.football)
        bk=self.read(self.basketball,BAO)
        def simulate(name,sp,*_):
            return {(FIVE,'FTB'):ft,(BAO,'BKT'):bk}.get((name,sp),('HTTP 503',{}))
        with patch('cloud_realtime_sniper.get',return_value=('HTTP 567',{})),patch('odds.download',side_effect=simulate):
            rows,meta,health=collect_odds(self.now)
        self.assertEqual(rows['football'][0]['quoteSource'],FIVE)
        self.assertEqual(rows['basketball'][0]['quoteSource'],BAO)
        self.assertEqual(health['footballOfficial'],'HTTP 567')
        self.assertEqual((health['basketball'],health['football']),('ok','ok'))

    def test_extra_price_groups(self):
        block='<tr class="bet-more-wrap">'+''.join(
            f'<p class="sbetbtn" data-type="jqs" data-value="{i}" data-sp="{i+2}.1"></p>'
            for i in range(8))+'</tr>'
        _,rows=self.read(self.football+block)
        self.assertEqual(next(iter(rows.values()))['otherSP']['TTG']['7'],9.1)
        _,rows=self.read(self.football+block.replace('9.1','--'))
        self.assertFalse(next(iter(rows.values()))['otherSP'])
        li='<input id="sps_80" value="1 2|1 2|1 2|'+' '.join(str(i) for i in range(2,14))+'">'
        _,rows=self.read(self.basketball.replace('</tr>',li+'</tr>'),BAO)
        values=next(iter(rows.values()))['otherSP']['WNM']
        self.assertEqual([values['11'],values['16'],values['01'],values['06']],[2,7,8,13])


class BoardChecks(unittest.TestCase):
    now=datetime(2026,12,27,10,10,tzinfo=CN)
    day=now.date()
    html="""<a class="date on" href="/basketballlive_lqjc-20261227.html">今天</a>
    <div class="m-team"><div class="left">
    <div class="row1"><span>周日315</span><span class="competition">NBA</span>
    <span>12-28 04:30</span><span class="status">未开赛</span></div>
    <div class="row2"><span class="name">雷霆</span></div>
    <div class="row3"><span class="name">火箭</span></div></div></div>"""

    def test_numbered_without_sp(self):
        rows=parse_board(self.html,'BKT',self.day,canon_team)
        row=rows[0]
        self.assertEqual((row['saleYmd'],row['matchYmd'],row['homeKey'],row['awayKey']),
                         ('2026-12-27','2026-12-28','HOU','OKC'))
        info=dict(football={},basketball={})
        board={('BKT',self.day):('ok',rows)}
        prices=dict(football=[],basketball=[])
        listing=reconcile_board(board,prices,info,self.now)
        self.assertEqual((listing[0]['state'],prices['basketball']),('waiting',[]))
        c=info['basketball']['bySaleDate']['2026-12-27']
        self.assertEqual((c['listed'],c['priced'],c['missing'],c['crossMidnight']),(1,0,['周日315'],1))
        prices['basketball'].append(dict(row,closed=False))
        self.assertEqual(reconcile_board(board,prices,info,self.now)[0]['state'],'priced')
        prices['basketball'][0].update(homeKey='OKC',awayKey='HOU')
        self.assertEqual(reconcile_board(board,prices,info,self.now)[0]['state'],'disputed')
        self.assertTrue(prices['basketball'][0]['fixtureMismatch'])

    def test_wrong_day_duplicates_and_year(self):
        with self.assertRaises(ValueError):
            parse_board(self.html.replace('20261227','20261226'),'BKT',self.day,canon_team)
        self.assertFalse(parse_board(self.html.replace('周日','周一'),'BKT',self.day,canon_team))
        self.assertFalse(parse_board(self.html+self.html.replace('雷霆','勇士'),'BKT',self.day,canon_team))
        html=self.html.replace('1227','1231').replace('周日','周四').replace('12-28','01-01')
        self.assertEqual(parse_board(html,'BKT',self.day.replace(day=31),canon_team)[0]['matchYmd'],'2027-01-01')

    def test_football_order(self):
        html="""<a class="date on" href="/footballlive_zqjc-20261227.html">今天</a>
          <li class="td"><div class="th"><span class="col">周日005</span>
          <span class="competition">英超</span><span class="time1">12-28 00:30</span>
          <span class="type">未开赛</span><span class="home"><span class="name">曼联</span></span>
          <span class="away"><span class="name">诺丁汉森林</span></span></div></li>"""
        x=parse_board(html,'FTB',self.day,canon_team)[0]
        self.assertEqual((x['code'],x['homeKey'],x['awayKey'],x['matchYmd']),('周日005','MUN','NFO','2026-12-28'))


class HistoryChecks(unittest.TestCase):
    def setUp(self):
        self.today=datetime(2026,12,27,tzinfo=CN).date()
        self.game=dict(sport='FTB',league='英超',eventId='FTB_A',matchYmd='2026-12-26',
                       time='12-26 22:00',phase='post',completed=True,homeKey='CRY',awayKey='ARS',sh=1,sa=2)

    def test_as_of_form_and_identity(self):
        games=[dict(self.game,eventId=str(i),matchYmd=str(self.today-timedelta(days=i+1)),
                    homeKey='ARS' if i%2 else 'CRY',awayKey='CRY' if i%2 else 'ARS') for i in range(24)]
        target=dict(self.game,eventId='FTB_X',matchYmd='2026-12-28',time='12-28 03:00',phase='pre',completed=False)
        profile=lambda rows: build_profiles([target],[target],rows,self.today)[0]
        original=profile(games)
        self.assertEqual((original['home']['n'],original['home']['recent']['w'],original['h2h']['l']),(24,2,12))
        self.assertNotIn('issue',original)
        self.assertEqual(original,profile(games+[games[0],dict(games[0],eventId='duplicate'),
            dict(self.game,matchYmd='2026-12-27'),dict(self.game,eventId='future',matchYmd='2026-12-29'),
            dict(self.game,eventId='old',matchYmd='2025-12-15'),dict(self.game,eventId='cup',league='杯赛'),
            dict(self.game,eventId='in',phase='in'),dict(self.game,eventId='scheduled',completed=False)]))
        changed=profile([dict(g,sh=4 if g['homeKey']=='ARS' else 0) for g in games])
        self.assertGreater(changed['meanAway'],original['meanAway'])
        self.assertIn('issue',profile(games[:4]))
        self.assertIn('issue',profile([dict(g,matchYmd=str(self.today-timedelta(days=i+100))) for i,g in enumerate(games)]))
        self.assertEqual(build_profiles([target],[target,target],games,self.today),[None])

    def test_disputed_and_exhibition_scores(self):
        self.assertFalse(finals([self.game,dict(self.game,sa=0)]))
        self.assertFalse(finals([self.game,dict(self.game,homeKey='MUN')]))
        b=dict(self.game,sport='BKT',league='NBA',homeKey='LAL',awayKey='MIA',sh=120,sa=119)
        self.assertEqual(len(finals([b])),1)
        self.assertFalse(finals([dict(b,seasonType=1),dict(b,homeKey='TEAMSTARS'),dict(b,sa=120),
                                 dict(b,sa=0),dict(b,matchYmd='2026-10-02')]))
        self.assertEqual((weight(False,21),weight(False,-22),weight(True,2)),(1,.35,1))

    def test_meetings_are_optional(self):
        book=FormBook()
        for i in range(20):
            book.add(('FTB','英超',self.today-timedelta(days=20-i),'CRY' if i%2 else 'ARS','NFO',1,0))
        profile=book.profile('FTB','英超','CRY','ARS',self.today)
        self.assertEqual(profile['h2h']['n'],0)
        self.assertNotIn('issue',profile)

    def test_history_merge_keeps_verified_results(self):
        tables={'英超':[self.game]}
        for response in (None,[],[dict(self.game,eventId='new')],[dict(self.game,completed=False)]):
            merge(tables,'英超',response)
            self.assertEqual(tables['英超'],[self.game])

    def test_euro_form_requires_correct_fixture_full_game_and_standings(self):
        parser=lambda s:BeautifulSoup(s,'html.parser')
        scores=''.join('<div class="tr">'+''.join('<div class="txt">'+s+'</div>'
                       for s in ['1',k,'6/4','60%','0','3-2','3-2','82','6-4','1连胜'])+'</div>'
                       for k in ('尤文图特','曼雷萨'))
        table=standings(parser('<title>西篮甲直播</title><div class="m-model-table2"><div class="tr">近10场</div>'+scores+'</div>'),
                        '西篮甲',canon_team)
        row=dict(home='尤文图特',away='曼雷萨',league='西篮甲',homeKey='JOVB',awayKey='曼雷萨',
                 matchYmd='2026-12-27',time='12-27 19:00')
        html="""<div class="m-match"><div class="left"><span class="name">（客）曼雷萨</span></div>
        <div class="right"><span class="name">尤文图特（主）</span></div><div class="centre">
        <span class="num2">西篮甲 2026-12-27 19:00</span><span class="num1">VS</span></div></div>"""
        for side,k in [('left','曼雷萨'),('right','尤文图特')]:
            html+=f'<div class="in-block"><div class="{side}"><div class="f-flex"><span>{k}</span></div>'
            html+='<table><tr></tr><tr><td>总</td><td>10</td><td>6</td><td>4</td></tr></table></div></div>'
        for label,day in [('全场','2026-09-04'),('半场','2026-09-03'),('全场','2026-12-30')]:
            html+=f'<div data-tabct="30场-{label}"><div class="m-table-history"><div class="row">'
            html+=''.join(f'<div>{s}</div>' for s in ['西篮甲',day,'尤文图特','77:87','曼雷萨','负','-10'])+'</div></div></div>'
        get=lambda s:detail(parser(s),row,table,self.today,canon_team)
        self.assertEqual(get(html)['h2h'],dict(n=1,w=0,d=0,l=1))
        self.assertIn('issue',get(html))
        self.assertIsNone(get(html.replace('19:00','16:00')))
        self.assertIsNone(get(html.replace('（客）曼雷萨','（客）尤文图特')))
        self.assertIsNone(get(html.replace('<td>10','<td>12')))


if __name__=='__main__':
    unittest.main()
