"""Integração do roteamento por canal com dados e destinos fictícios."""
import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import monitor
import appliance


def config(n, slots, **overrides):
    data = dict(bot_id=n, stations=slots, owner='34567', chat='-12345', enabled=True,
                token=str(50000+n)+':'+'T'*33, daily_time='08:00', daily_enabled=False,
                routes=dict(alerts=['group'],reports=['private']))
    return dict(data,**overrides)


class MultiBot(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.api = patch('monitor.tg_api').start()
        self.addCleanup(patch.stopall)
        self.bots = monitor.Bots(self.home)
        self.h = appliance.History(self.home/'history.sqlite')
        rows = json.loads(Path('presets.json').read_text())
        for i,row in enumerate(rows,1):
            row.update(enabled=True,port='123456789abc:'+str(i))
        self.fm = monitor.Monitor(rows,self.bots.emit,True,history=self.h)
        self.ok = dict(audio=-12,pilot=-22,rds=-35,rf=-21,clip=0)

    def flush(self, bots=None):
        with patch('monitor.deliver') as delivery:
            for bot in (bots or self.bots).items:
                for dest in monitor.TARGETS:
                    while bot.flush(dest):
                        pass
            return [c.args for c in delivery.call_args_list]

    def test_four_bots_and_four_receivers_shared_group(self):
        matrix = [[1],[2,4],[1,2,3,4],[1,3]]
        for i,slots in enumerate(matrix,1):
            self.bots.configure(config(i,slots))
        for channel in self.fm.channels:
            channel.fault('USB')
            channel.update(self.ok)
        restarted = monitor.Bots(self.home)
        self.assertEqual([b['stations'] for b in restarted.public()],matrix)
        rows = self.flush(restarted)
        for n,slots in enumerate(matrix,1):
            notices = [item.graphic for token,dest,item,priv in rows
                       if token==config(n,slots)['token'] and dest==-12345 and not priv]
            self.assertEqual([(g['slot'],g['recovered']) for g in notices],
                             [(slot,recovery) for slot in slots for recovery in (False,True)])
        self.assertEqual(len(rows),18)
        self.assertEqual(self.flush(restarted),[])

    def test_migrate_and_narrow_pending_alerts(self):
        old = config(1,[])
        del old['bot_id'],old['stations']
        monitor.write_json(self.home/'telegram.json',old)
        original = monitor.Bot(self.home)
        original.emit('Pendente')
        self.bots=monitor.Bots(self.home)
        self.assertEqual(self.bots.public()[0]['stations'],[1,2,3,4])
        self.assertTrue(all(not c['enabled'] for c in self.bots.public()[1:]))
        self.assertEqual(self.flush()[0][2],'Pendente')
        self.bots.items[0].emit('Sem identificação de canal')
        self.fm.emit = self.bots.emit
        for c in self.fm.channels:
            c.fault('USB')
        self.bots.configure(config(1,[2],token=''))
        result=self.flush(monitor.Bots(self.home))
        self.assertEqual([r[2].graphic['slot'] for r in result],[2])
        self.assertEqual(result[0][0],old['token'])

    def test_bot_edits_disabling_and_retries_are_independent(self):
        for i in [1,2,3,4]:
            self.bots.configure(config(i,[1]))
        self.fm.channels[0].fault('USB')
        self.bots.configure(config(2,[1],enabled=False))
        self.bots.configure(config(4,[1],token='56789:'+'b'*30))
        with patch('monitor.deliver',side_effect=OSError),self.assertRaises(OSError):
            self.bots.items[0].flush('group')
        with patch('monitor.deliver') as sent:
            self.bots.items[2].flush('group')
            self.assertEqual(sent.call_args.args[0],config(3,[1])['token'])
        self.bots.configure(config(2,[1],token=''))
        self.assertEqual([row[0] for row in self.flush()],[config(1,[1])['token']])

    def test_invalid_slots_duplicate_tokens_and_secret_handling(self):
        for bad in ([],[True],[0],[5],[1,1],[1.5],1,None,['1']):
            with self.assertRaises(ValueError):
                self.bots.configure(config(1,bad))
        for bad in (False,5,-1,'2',None):
            with self.assertRaises(ValueError):
                self.bots.select({'bot_id':bad})
        self.api.assert_not_called()
        first=config(1,[1])
        self.bots.configure(first)
        second=config(2,[2])
        for token in (first['token'],'50001:'+'Y'*34):
            with self.assertRaises(monitor.BotSelectionError):
                self.bots.configure(dict(second,token=token))
        response,audit=self.bots.configure(second)
        self.assertNotIn(second['token'],json.dumps(self.bots.public())+audit)
        self.assertIn('Bot 2',audit)
        self.assertIn('Canais · 2',audit)
        self.assertEqual(response['stations'],[2])
        self.assertEqual((self.home/'telegram-2.json').stat().st_mode&0o777,0o600)

    def test_queries_and_daily_reports_are_scoped_before_totals(self):
        now=dt.datetime(2026,12,24,8,0,tzinfo=monitor.BRASILIA)
        with patch('monitor.brasilia_now',return_value=now):
            self.bots.configure(config(3,[2],daily_enabled=True))
        with patch('time.time',return_value=now.timestamp()):
            for c in self.fm.channels:
                c.fault('USB')
            self.fm.channels[2].update(self.ok)
            while not self.h.queue.empty():
                self.h.collect(self.h.queue.get_nowait())
            self.h.flush(int(now.timestamp()))
            def mark(barrier):
                barrier.last_id=self.h.last_id
                barrier.set()
            with patch.object(self.h.queue,'put_nowait',side_effect=mark):
                report=self.fm.command('/falhas',(2,))
                self.assertIn('1 ocorrência',report)
                self.assertNotIn('parcial',report)
                self.assertTrue(self.bots.items[2].schedule_once(self.fm,now))
                self.assertFalse(self.bots.items[2].schedule_once(self.fm,now))
            pending=self.flush()
            self.assertEqual([dest for _,dest,*_ in pending],[34567,-12345])
            for message in [report,pending[0][2],self.fm.command('/status',(2,)),self.fm.command('/ultimo',(2,))]:
                self.assertEqual(len(message.graphic['panels']),1)
                self.assertIn('Jovem Pan',message)
                self.assertNotIn('Classic Pan',message)
            self.api.return_value=[dict(update_id=9,message={'chat':{'id':34567,'type':'private'},
                                     'from':{'id':34567},'text':'/status'})]
            with patch('monitor.deliver') as d:
                monitor.telegram(self.fm,'simulado',34567,stations=(2,))
                self.assertNotIn('Classic Pan',d.call_args.args[2])

    def types(self, *slots):
        return {str(i+1): list(slots[i]) if i<len(slots) else [] for i in range(4)}

    def feed(self, index, count, **levels):
        for _ in range(count):
            self.fm.channels[index].update(dict(self.ok,**levels))

    def test_simultaneous_silence_separate_and_recurrence(self):
        self.bots.configure(config(1,[1,2]))
        self.feed(0,40,audio=-52.7)
        first=self.flush()
        self.assertEqual(len(first),1)
        self.assertEqual(first[0][2].graphic['slot'],1)
        self.feed(1,40,audio=-55.2)
        self.feed(0,8)
        self.feed(1,8)
        self.feed(0,40,audio=-52.7)
        self.feed(0,8)
        events=[r[2].graphic for r in first+self.flush()]
        self.assertEqual([(g['slot'],g['recovered']) for g in events],
                         [(1,False),(2,False),(1,True),(2,True),(1,False),(1,True)])
        self.assertNotEqual(events[0]['event_id'],events[4]['event_id'])

    def test_escalation_one_alert_per_destination_and_matching_return(self):
        for n,keys in enumerate((['audio','silence'],['audio'],['silence'],[]),1):
            self.bots.configure(config(n,[1],alert_types=self.types(keys),
                                       routes=dict(alerts=['private','group'],reports=[])))
        self.feed(0,40,audio=-43)
        opened=self.flush()
        self.assertEqual(len(opened),4)
        self.feed(0,40,audio=-55)
        escalated=self.flush()
        self.assertEqual(len(escalated),2)
        self.assertTrue(all(x[0]==config(3,[1])['token'] for x in escalated))
        self.assertIn('silêncio',self.fm.channels[0].active['audio'])
        self.feed(0,8)
        recovery=self.flush()
        self.assertEqual(len(recovery),6)
        for token,target,notice,_ in opened+escalated:
            matches=[x[2] for x in recovery if x[:2]==(token,target)]
            self.assertEqual(len(matches),1)
            self.assertEqual(matches[0].graphic['label'],notice.graphic['label'])
            self.assertIn(notice.graphic['label'],matches[0])
            self.assertEqual(matches[0].graphic['event_id'],notice.graphic['event_id'])

    def test_sdr_change_and_replay_after_queue_reopen(self):
        self.bots.configure(config(1,[1]))
        a=self.fm.channels[0]
        a.fault('Sem leitura USB')
        a.fault('Tempo esgotado')
        a.fault('Sem leitura USB')
        opening=self.flush()
        self.assertEqual(len(opening),1)
        restarted=monitor.Bots(self.home)
        restarted.emit(opening[0][2])
        self.assertEqual(self.flush(restarted),[])
        a.update(self.ok)
        end=self.flush()
        self.assertEqual(len(end),1)
        restarted.emit(end[0][2])
        restarted.emit(opening[0][2])
        self.assertEqual(self.flush(restarted),[])

    def test_filters_by_channel_recheck_pending_and_keep_other_metrics(self):
        filters=self.types(['rf'],['rds','pilot'],['clip'],['sdr'])
        response,audit=self.bots.configure(config(1,[1,2,3,4],alert_types=filters))
        self.assertIn('Canal 3 · Saturação',audit)
        self.assertEqual(set(response['alert_types']['2']),{'rds','pilot'})
        self.feed(0,40,rf=-60)
        self.feed(1,40,pilot=-46,rds=-68,audio=-55)
        self.feed(2,1,clip=.3)
        self.fm.channels[3].fault('USB')
        for i in range(4):
            self.feed(i,8)
        sent=self.flush(monitor.Bots(self.home))
        self.assertEqual(len(sent),10)
        self.assertEqual({(x.graphic['slot'],monitor.alert_category(x.graphic)) for _,_,x,_ in sent},
                         {(1,'rf'),(2,'rds'),(2,'pilot'),(3,'clip'),(4,'sdr')})
        self.feed(0,40,rf=-60)
        self.bots.configure(config(1,[1,2,3,4],alert_types=self.types(['audio'])))
        self.feed(0,8)
        self.assertFalse(self.flush())
        self.assertIn('Classic Pan',self.fm.command('/status'))
        self.assertIn('RF baixa',str(self.fm.log))

    def test_migration_and_invalid_type_selections(self):
        legacy=config(1,[1,4])
        self.bots.configure(legacy)
        self.assertEqual(self.bots.public()[0]['alert_types'],self.types(*([monitor.ALERT_TYPES]*4)))
        for bad in [None,[],{'1':['rf']},self.types(['rf','rf']),self.types(['invalid']),
                    self.types([True]),dict(self.types(),**{'2':'rf'})]:
            with self.assertRaises(monitor.BotSelectionError):
                self.bots.configure(dict(legacy,alert_types=bad))
        self.assertEqual(self.bots.public()[0]['stations'],[1,4])
        self.bots.configure(dict(legacy,alert_types=self.types(['pilot'])))
        self.bots.configure(legacy)
        self.assertEqual(monitor.Bots(self.home).public()[0]['alert_types'],self.types(['pilot']))

    def test_timeout_keeps_one_pending_until_success(self):
        self.bots.configure(config(1,[1]))
        self.fm.channels[0].fault('USB')
        with patch('monitor.telegram_photo',side_effect=TimeoutError),self.assertRaises(TimeoutError):
            self.bots.items[0].flush('group')
        self.assertNotIn('sendMessage',[c.args[1] for c in self.api.call_args_list])
        self.assertEqual(len(self.flush()),1)
        self.assertEqual(self.flush(),[])
