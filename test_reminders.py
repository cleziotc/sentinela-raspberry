"""Bancada sem rede, com relógio controlado e filas SQLite reais."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import monitor
from test_bots import config


class ReminderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.now = 1700000000.
        self.calls = []
        self.addCleanup(patch.stopall)
        patch('monitor.time.time',side_effect=lambda:self.now).start()
        patch('monitor.time.monotonic',side_effect=lambda:self.now).start()
        self.api = patch('monitor.tg_api',side_effect=self.telegram).start()
        self.delivery = patch('monitor.deliver').start()
        self.start()

    def start(self):
        rows = json.loads(Path('presets.json').read_text())
        for n,p in enumerate(rows):
            p.update(enabled=True,port=f'123456789abc:{n+1}')
        self.bots = monitor.Bots(self.home)
        self.b = self.bots.items[0]
        self.fm = monitor.Monitor(rows,self.bots.emit,True)
        self.fm.audit = Mock()
        self.fm.bot = self.bots
        for b in self.bots.items:
            b.restore(self.fm)

    def telegram(self, token, method, **kw):
        self.calls.append((method,kw))
        return {'message_id':len(self.calls)}

    def sent(self, method='sendMessage'):
        return [dict(kw,mid=i) for i,(name,kw) in enumerate(self.calls,1) if name==method]

    def setup_bot(self,slots=(1,),targets=('group',),**opts):
        rules = monitor.reminder_rules({})
        for n in slots:
            rules[str(n)].update(dict(enabled=True,types=list(monitor.ALERT_TYPES),interval=1)|opts)
        return self.bots.configure(config(1,list(slots),reminders=rules,technicians=['987'],
                                   routes=dict(alerts=list(targets),reports=[])))[0]

    def feed(self, slot=1, seconds=10, **kw):
        c = self.fm.channels[slot-1]
        for _ in range(4*seconds):
            self.now += .25
            c.update(dict(audio=-12,pilot=-20,rds=-32,rf=-14,clip=0)|kw)

    def tick(self, seconds=0, key='group'):
        self.now += seconds
        self.b.wake[key].clear()
        while self.b.flush(key):
            pass
        self.b.tick(key)

    def press(self, msg, action, uid=34567, dest=None):
        buttons = msg['reply_markup']['inline_keyboard']
        data = next(b['callback_data'] for row in buttons for b in row if b['callback_data'].endswith(':'+action))
        self.assertLessEqual(len(data.encode()),64)
        self.b.callback(self.b.config,{'id':'123','data':data,'from':{'id':uid,'first_name':'Teste'},
            'message':dict(chat={'id':dest or msg['chat_id']},message_id=msg.get('message_id',msg['mid']))})
        return self.sent('answerCallbackQuery')[-1]['text']

    def test_defaults_validation_and_scope(self):
        result,_ = self.bots.configure(config(1,[1]))
        self.assertFalse(any(r['enabled'] for r in result['reminders'].values()))
        self.feed(audio=-55)
        self.tick(400)
        self.assertFalse(self.sent())
        for opts in [dict(interval=0),dict(interval=True),dict(interval=1441),dict(enabled=1),
                     dict(types=[]),dict(types=['sdr','sdr']),dict(resume=-1),dict(types=['bad'])]:
            with self.assertRaises(monitor.BotSelectionError):
                self.setup_bot(**opts)
        with self.assertRaises(monitor.BotSelectionError):
            self.bots.configure(config(1,[1],technicians=['@operador']))
        with self.assertRaises(monitor.BotSelectionError):
            self.bots.configure(config(1,[1],alert_types={str(n):[] for n in range(1,5)},
                                reminders={'1':dict(monitor.reminder_rules({})['1'],enabled=True,types=['audio']),
                                           **{k:v for k,v in monitor.reminder_rules({}).items() if k!='1'}}))

    def test_trigger_grouping_filter_partial_normalization_and_pinning(self):
        self.setup_bot(types=['audio','pilot'],pin=True)
        self.feed(audio=-44,pilot=-46,rds=-55)
        self.tick(54)
        self.assertEqual(self.delivery.call_count,3)
        self.assertFalse(self.sent())
        self.tick(1)
        self.assertEqual(len(self.sent()),1)
        msg = self.sent()[0]
        self.assertIn('Áudio baixo · 00:01:05',msg['text'])
        self.assertIn('Piloto',msg['text'])
        self.assertNotIn('RDS',msg['text'])
        self.assertFalse(msg['disable_notification'])
        self.assertEqual(self.sent('pinChatMessage')[0]['message_id'],msg['mid'])
        self.feed(seconds=2,pilot=-46)
        self.tick(58)
        self.assertEqual(len(self.sent()),2)
        self.assertNotIn('Áudio',self.sent()[-1]['text'])
        self.assertEqual(self.sent('unpinChatMessage')[0]['message_id'],msg['mid'])
        self.feed(seconds=2)
        self.tick(600)
        self.assertEqual(len(self.sent()),2)
        self.assertEqual(len(self.sent('unpinChatMessage')),2)
        self.assertEqual(self.delivery.call_count,6)
        self.assertTrue(all(c.args[2].graphic['type']=='event' for c in self.delivery.call_args_list))
        self.assertFalse(any(self.b.queues['group'].rem.data.values()))

    def test_recognition_is_scoped_authorized_and_reversible(self):
        self.setup_bot(targets=['group','private'],resume=0)
        self.feed(audio=-55)
        self.tick(60)
        self.tick(key='private')
        msg = self.sent()[0]
        self.assertIn('Somente',self.press(msg,'ack',1234))
        self.assertIn('expirado',self.press(msg,'ack',dest=34567))
        self.assertIn('silêncio',self.press(msg,'status'))
        self.assertIn('Ciente',self.press(msg,'ack',987))
        self.assertIn('expirado',self.press(msg,'ack'))
        edit = self.sent('editMessageText')[-1]
        self.assertIn('Teste',edit['text'])
        self.assertEqual(self.fm.state(display=True)['channels'][0]['incidents'][0]['marks'],
                         [dict(mode='ack',target='group',bot=1)])
        self.tick(3600)
        self.tick(key='private')
        self.assertEqual([c['chat_id'] for c in self.sent()],[-12345,34567,34567])
        self.feed(audio=-55,pilot=-46)
        self.tick(60)
        self.assertIn('Piloto',self.sent()[-1]['text'])
        self.assertNotIn('silêncio',self.sent()[-1]['text'])
        self.assertIn('reativados',self.press(edit,'on'))
        self.tick(60)
        self.assertIn('silêncio',self.sent()[-1]['text'])
        self.assertTrue(self.fm.audit.record.called)

    def test_restart_pause_outage_and_fresh_occurrence(self):
        self.setup_bot()
        self.feed(audio=-55)
        self.tick(60)
        self.press(self.sent()[0],'15')
        self.start()
        self.tick(120)
        self.feed(seconds=1,audio=-55)
        self.tick(778)
        self.assertEqual(len(self.sent()),1)
        self.tick(1)
        self.assertEqual(len(self.sent()),2)
        self.assertEqual(self.delivery.call_count,1)
        self.api.side_effect=ValueError('offline')
        with self.assertRaises(ValueError):
            self.tick(3600)
        self.api.side_effect=self.telegram
        self.tick(3600)
        self.tick(59)
        self.assertEqual(len(self.sent()),3)
        self.press(self.sent()[-1],'ack')
        self.feed(seconds=2)
        self.feed(audio=-55)
        self.tick(60)
        self.assertEqual(len(self.sent()),4)
        self.assertEqual(self.delivery.call_count,3)
        self.start()
        self.tick(600)
        self.feed(seconds=2)
        self.tick()
        self.assertEqual(len(self.sent()),4)
        self.assertTrue(self.delivery.call_args.args[2].graphic['recovered'])

    def test_suppress_dependent_measurements(self):
        self.setup_bot()
        self.feed(audio=-45,rds=-55,pilot=-40)
        self.feed(seconds=3,rf=-50)
        self.tick(60)
        self.assertIn('RF baixa',self.sent()[0]['text'])
        self.assertNotIn('Piloto',self.sent()[0]['text'])
        self.fm.channels[0].fault('USB')
        self.tick(60)
        self.assertIn('Falha no receptor',self.sent()[-1]['text'])
        self.assertNotIn('RF baixa',self.sent()[-1]['text'])

    def test_separate_stations_ungrouped_and_auto_resume(self):
        self.setup_bot([1,2],group=False,resume=2)
        self.feed(audio=-45,rds=-55)
        self.feed(2,audio=-55)
        self.tick(60)
        self.assertEqual(len(self.sent()),3)
        self.assertIn('Jovem Pan',self.sent()[-1]['text'])
        self.press(self.sent()[-1],'ack')
        self.tick(60)
        self.assertEqual(len(self.sent()),5)
        self.tick(60)
        self.assertEqual(len(self.sent()),8)

    def test_disable_cleans_up_buttons_and_pin(self):
        self.setup_bot(pin=True)
        self.feed(audio=-55)
        self.tick(60)
        self.setup_bot(enabled=False)
        self.tick(60)
        self.assertEqual(len(self.sent('unpinChatMessage')),1)
        self.assertIn('expirado',self.press(self.sent()[0],'ack'))
        self.assertEqual(len(self.sent()),1)
