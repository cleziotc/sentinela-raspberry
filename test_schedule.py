"""Agendamento do Telegram com relógio controlado, sem rede e sem credenciais reais."""
import datetime as dt
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import monitor


class Schedule(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.now = dt.datetime(2026,12,22,7,59,59,tzinfo=monitor.BRASILIA)
        self.cfg = dict(enabled=True, owner='123', chat='', token='123456:'+'x'*36,
                        daily_enabled=True, daily_time='08:00')
        self.bot = monitor.Bot(self.home)
        self.report = monitor.daily_notice(int(self.now.timestamp()),
            [(1,'FM A',88.3),(2,'FM B',91.1)],[],[])
        self.radio = Mock()
        self.radio.daily.return_value = self.report
        api = patch('monitor.tg_api')
        self.api = api.start()
        self.addCleanup(api.stop)

    def save(self, **changes):
        with patch('monitor.brasilia_now',return_value=self.now):
            return self.bot.configure(dict(self.cfg,**changes))

    def tick(self, **delta):
        self.now += dt.timedelta(**delta)
        return self.bot.schedule_once(self.radio,self.now)

    def test_upgrade_disabled_by_default(self):
        legacy = {k:self.cfg[k] for k in ('owner','token','enabled','chat')}
        legacy['chat'] = legacy['owner']
        monitor.write_json(self.bot.path,legacy)
        self.bot = monitor.Bot(self.home)
        self.assertFalse(self.bot.public()['daily_enabled'])
        self.assertFalse(self.tick(hours=3))
        self.radio.daily.assert_not_called()
        self.save(token='',daily_time='13:00')
        self.assertEqual(self.bot.config['token'],self.cfg['token'])
        self.assertNotIn('token',self.bot.public())
        self.assertEqual(monitor.Bot(self.home).public()['daily_time'],'13:00')

    def test_reboot_outage_and_next_day(self):
        self.save()
        self.assertFalse(self.tick())
        self.assertTrue(self.tick(seconds=1))
        self.assertFalse(self.tick(seconds=5))
        self.bot = monitor.Bot(self.home)
        self.assertFalse(self.tick(minutes=1))
        self.radio.daily.assert_called_once_with(1)
        sent = []
        self.bot.queues['private'].flush(sent.append)
        self.assertEqual(sent,[self.report])
        self.assertEqual(sent[0].graphic,self.report.graphic)
        self.bot = monitor.Bot(self.home)
        self.assertFalse(self.tick(hours=1))
        self.save(daily_time='10:00')
        self.assertFalse(self.tick(hours=2))
        self.bot = monitor.Bot(self.home)
        self.assertTrue(self.tick(days=1))
        self.assertFalse(self.tick(minutes=10))

    def test_past_time_and_midnight(self):
        self.save(daily_time='00:00')
        self.assertFalse(self.tick())
        self.now=self.now.replace(hour=23,minute=59,second=59)
        self.assertTrue(self.tick(seconds=1))
        self.assertEqual(self.bot.queues['private'].last_day,'2026-12-23')
        self.assertEqual(self.now.astimezone(dt.timezone.utc).hour,3)

    def test_unavailable_history_retries(self):
        self.save()
        self.radio.daily.side_effect=['Histórico indisponível',self.report]
        self.assertFalse(self.tick(seconds=2))
        self.assertTrue(self.tick(seconds=5))
        sent = []
        self.bot.queues['private'].flush(sent.append)
        self.assertEqual(sent,[self.report])

    def test_group_and_cancel_preserves_alerts(self):
        self.save(chat='-100123')
        self.assertTrue(self.tick(seconds=1))
        self.bot.emit('Alerta')
        self.assertIn('-100123',self.bot.queues['group'].path)
        self.save(chat='-100123',daily_enabled=False)
        self.assertFalse(self.tick(days=1))
        sent = []
        self.bot.queues['group'].flush(sent.append)
        self.assertEqual(sent,['Alerta'])
        self.save(enabled=False)
        self.assertFalse(self.bot.public()['daily_enabled'])
        self.assertFalse(self.tick(days=1))

    def test_change_while_reading_history(self):
        self.save()
        def change(page):
            self.save(chat='-100456')
            return self.report
        self.radio.daily.side_effect=change
        self.assertFalse(self.tick(seconds=1))
        self.assertEqual(self.bot.queues['group'].last_day,'')

    def test_invalid_schedules(self):
        for bad in ['24:00','12:60','7:05','12:00:01',None,'',123,'０８:００']:
            with self.assertRaises(ValueError):
                self.save(daily_time=bad)
        for value in (1,'true',None):
            with self.assertRaises(ValueError):
                self.save(daily_enabled=value)
        self.api.assert_not_called()
        self.assertFalse(self.bot.path.exists())

    def test_atomic_marker(self):
        self.save()
        q = self.bot.queues['private']
        other = monitor.Queue(q.path)
        day='2026-12-22'
        with self.assertRaises(TypeError):
            q.put(monitor.Notice('a',{'bad':object()}),day)
        self.assertTrue(q.put(self.report,day))
        self.assertFalse(other.put(self.report,day))
        with sqlite3.connect(q.path) as db:
            self.assertEqual(db.execute('select count(*) from outbox').fetchone()[0],1)


class Destinations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.now = dt.datetime(2026,12,22,7,59,59,tzinfo=monitor.BRASILIA)
        self.cfg = dict(enabled=True, owner='321', chat='-100456', token='123456:'+'t'*35,
                        daily_enabled=True, daily_time='08:00')
        self.bot = monitor.Bot(self.home)
        self.radio = Mock()
        self.report = monitor.Notice('Relatório',{'summary':[1,2]})
        self.radio.daily.return_value = self.report
        api = patch('monitor.tg_api')
        self.api = api.start()
        self.addCleanup(api.stop)
        self.both = ['private','group']

    def save(self, alerts=None, reports=None, **changes):
        routes = dict(alerts=self.both if alerts is None else alerts,
                      reports=self.both if reports is None else reports)
        with patch('monitor.brasilia_now',return_value=self.now):
            return self.bot.configure(dict(self.cfg,routes=routes,**changes))

    def tick(self, **delta):
        self.now += dt.timedelta(**delta)
        return self.bot.schedule_once(self.radio,self.now)

    def test_upgrade_group_only_then_opt_in(self):
        monitor.write_json(self.bot.path,dict(self.cfg,daily_from='2026-12-21'))
        self.bot = monitor.Bot(self.home)
        self.assertEqual(self.bot.public()['routes'],dict(alerts=['group'],reports=['group']))
        self.bot.emit('Antes')
        self.save(token='')
        self.api.assert_any_call(self.cfg['token'],'getChat',chat_id=321)
        self.bot = monitor.Bot(self.home)
        self.assertEqual(self.bot.public()['routes'],dict(alerts=self.both,reports=self.both))
        self.assertNotIn('token',self.bot.public())
        self.bot.emit(monitor.Notice('Depois',{'level':3}))
        self.bot.emit('Normalizado')
        with patch('monitor.deliver') as send:
            self.bot.flush('private')
            self.bot.flush('group')
            self.assertEqual([(c.args[1],c.args[2],c.args[3]) for c in send.call_args_list],
                  [(321,'Depois',True),(321,'Normalizado',True),(-100456,'Antes',False),
                   (-100456,'Depois',False),(-100456,'Normalizado',False)])
            self.assertEqual(send.call_args_list[0].args[2].graphic,{'level':3})

    def test_independent_retry_in_both_directions(self):
        self.save()
        for bad,good in (('group','private'),('private','group')):
            self.bot.emit('Alerta')
            with patch('monitor.deliver',side_effect=ValueError), self.assertRaises(ValueError):
                self.bot.flush(bad)
            with patch('monitor.deliver') as send:
                self.bot.flush(good)
                send.assert_called_once()
                self.bot = monitor.Bot(self.home)
                self.bot.flush(good)
                send.assert_called_once()
                self.bot.flush(bad)
                self.assertEqual({c.args[1] for c in send.call_args_list},{321,-100456})
                self.assertEqual(send.call_count,2)

    def test_one_report_per_destination_after_restart(self):
        self.save()
        self.assertTrue(self.tick(seconds=1))
        self.bot = monitor.Bot(self.home)
        self.assertFalse(self.tick(minutes=1))
        self.radio.daily.assert_called_once_with(1)
        with patch('monitor.deliver') as send:
            for k in self.both:
                self.bot.flush(k)
            self.assertEqual([c.args[1] for c in send.call_args_list],[321,-100456])
            self.assertTrue(all(c.args[2].graphic==self.report.graphic for c in send.call_args_list))
        self.assertTrue(self.tick(days=1))

    def test_split_routes_remove_pending_and_schedule(self):
        self.save()
        self.bot.emit('Alerta')
        self.assertTrue(self.tick(seconds=2))
        self.save(alerts=['private'],reports=['group'])
        with patch('monitor.deliver') as send:
            self.bot.flush('private')
            self.bot.flush('group')
            self.assertEqual([(c.args[1],c.args[2]) for c in send.call_args_list],
                             [(321,'Alerta'),(-100456,self.report)])
        self.save(alerts=['group'],reports=['private'])
        self.bot.emit('Normalização')
        self.assertTrue(self.tick(days=1))
        with patch('monitor.deliver') as send:
            self.bot.flush('private')
            self.bot.flush('group')
            self.assertEqual([(c.args[1],c.args[2]) for c in send.call_args_list],
                             [(321,self.report),(-100456,'Normalização')])

    def test_added_after_time_preserves_old_schedule(self):
        self.save(alerts=['group'],reports=['group'])
        self.now = self.now.replace(hour=12)
        self.save()
        self.assertTrue(self.tick())
        self.assertEqual(self.bot.queues['private'].last_day,'')
        self.assertEqual(self.bot.queues['group'].last_day,'2026-12-22')
        self.assertTrue(self.tick(days=1))
        self.assertEqual(self.bot.queues['private'].last_day,'2026-12-23')

    def test_distinct_test_destinations_and_partial_failure(self):
        self.save()
        with patch('monitor.deliver',side_effect=[ValueError(),None]) as send:
            self.assertEqual(self.bot.test()['tests'],dict(private=False,group=True))
            self.assertEqual([c.args[1] for c in send.call_args_list],[321,-100456])
        self.save(alerts=['private'],daily_enabled=False)
        with patch('monitor.deliver') as send:
            self.assertEqual(self.bot.test()['tests'],dict(private=True))
            send.assert_called_once()

    def test_invalid_routes_and_redacted_audit(self):
        for invalid in [dict(chat=''),dict(reports=[]),dict(alerts=['group','group']),
                        dict(alerts=['intruso']),dict(alerts='private'),
                        dict(daily_enabled=False,alerts=[])]:
            with self.assertRaises(ValueError):
                self.save(**invalid)
        self.api.assert_not_called()
        self.save(alerts=['group'],reports=['group'])
        before = self.bot.config
        self.save()
        detail = monitor.bot_detail(before,self.bot.config)
        self.assertIn('Alertas · Privado ativado',detail)
        self.assertIn('Relatório · Privado ativado',detail)
        for secret in (self.cfg['owner'],self.cfg['chat'],self.cfg['token']):
            self.assertNotIn(secret,detail)
