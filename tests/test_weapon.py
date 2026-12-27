"""Game-free checks for the comparison runner."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import compare_weapon as weapon
import compare_replay as replay
import store_evidence as store


class WeaponTests(unittest.TestCase):
    def test_pins(self):
        self.assertEqual({k: replay.sha(v) for k, v in weapon.SCHEDULES.items()}, replay.FOLLOW_UP)
        self.assertEqual(weapon.resume(False).replace(b'#', b''), weapon.resume(True))

    def test_sequence(self):
        log = ('[script] +12.60s keydown UP (0x26)\n'
               '[openmib-use] tick=220311 before=19 after=18 effects=123 state=0123456789abcdef\n'
               '[snap] pressed -> test\n'
               '[openmib-use] summary mode=native handled=1 fallback=0 mismatches=0\n')
        self.assertEqual(weapon.activations(log, 'native', 'ny_again')[0]['after'], 18)
        for a, b in [('220311', '220312'), ('before=19', 'before=18'), ('after=18', 'after=19'),
                     ('123 state', '132 state'), ('effects=123', 'effects=13'), ('UP', 'ALT'),
                     ('789a', '789g'), ('fallback=0', 'fallback=1'), ('native', 'shadow'),
                     ('handled=1', 'handled=0'), ('mismatches=0', 'mismatches=1'), ('pressed', 'aimed')]:
            with self.subTest(change=a), self.assertRaises(ValueError):
                weapon.activations(log.replace(a, b), 'native', 'ny_again')
        with self.assertRaises(ValueError):
            weapon.activations(log+log, 'native', 'ny_again')
        with self.assertRaises(ValueError):
            weapon.activations(log, 'native', 'dry')

    def test_held(self):
        start = '[script] +11.30s keydown UP (0x26)\n'
        events = [f'[openmib-use] tick={214131+25960*i} before={20-i} after={19-i} '
                  'effects=123 state=0123456789abcdef\n' for i in range(20)]
        end = ('[snap] settled -> test\n[script] +40.10s keydown UP (0x26)\n'
               '[openmib-use] summary mode=shadow handled=20 fallback=0 mismatches=0\n')
        self.assertEqual(len(weapon.activations(start+''.join(events)+end, 'shadow', 'ny_empty')), 20)
        for sequence in [events[::-1], events[:-1], events + events[:1]]:
            with self.assertRaises(ValueError):
                weapon.activations(start+''.join(sequence)+end, 'shadow', 'ny_empty')

    def test_short_empty_press(self):
        log = ('[script] +12.60s keydown UP (0x26)\n'
               '[openmib-empty] tick=219131 stages=123 flags=4 frame=4 sound=abc0123456789def state=0123456789abcdef\n'
               '[openmib-empty] tick=220311 stages=123 flags=4 frame=4 sound=abc0123456789def state=fedcba9876543210\n'
               '[snap] pressed -> test\n'
               '[openmib-empty] summary mode=native handled=2 other=0 fallback=0 mismatches=0\n')
        self.assertIsNone(weapon.empty_checks('', 'native', 'dry', 'abc0123456789def'))
        result = weapon.empty_checks(log, 'native', 'dry', 'abc0123456789def')
        self.assertEqual([event['tick'] for event in result['events']], [219131, 220311])
        for a, b in [('219131', '219132'), ('123 flags', '132 flags'), ('flags=4', 'flags=6'),
                     ('frame=4', 'frame=0'), ('abc0', 'aac0'), ('789a', '789g'), ('UP', 'ALT'), ('pressed', 'aimed'),
                     ('fallback=0', 'fallback=1'), ('handled=2', 'handled=0'), ('other=0', 'other=1'),
                     ('mismatches=0', 'mismatches=1'), ('mode=native', 'mode=shadow')]:
            with self.subTest(change=a), self.assertRaises(ValueError):
                weapon.empty_checks(log.replace(a, b), 'native', 'dry', 'abc0123456789def')
        for data, phase in [(log+log, 'dry'), (log, 'ny_again'), (log, 'ny_empty')]:
            with self.assertRaises(ValueError):
                weapon.empty_checks(data, 'native', phase, 'abc0123456789def')

    def test_held_empty_groups(self):
        def group(first, count):
            return ''.join(f'[openmib-empty] tick={first+1180*i} stages=123 flags=4 frame=4 '
                           'sound=abc0123456789def state=0123456789abcdef\n' for i in range(count))
        start = ('[script] +11.30s keydown UP (0x26)\n'
                 '[openmib-use] tick=707371 before=1 after=0 effects=123 state=0123456789abcdef\n')
        split = '[snap] settled -> test\n[script] +40.10s keydown UP (0x26)\n'
        end = ('[snap] last -> test\n'
               '[openmib-empty] summary mode=shadow handled=40 other=60 fallback=0 mismatches=0\n')
        a, b = group(732151, 34), group(788791, 6)
        result = weapon.empty_checks(start+a+split+b+end, 'shadow', 'ny_empty', 'abc0123456789def')
        self.assertEqual(len(result['events']), 40)
        for data in [start+a+b+split+end, start+a+split+end, a+start+split+b+end,
                     start+a+split+b+end.replace('other=60', 'other=40')]:
            with self.assertRaises(ValueError):
                weapon.empty_checks(data, 'shadow', 'ny_empty', 'abc0123456789def')

    def test_preserve_sound_bytes(self):
        data = bytearray(200)
        row = {'weapons': [[1, 25, 200]]}
        data[115:128] = b'12345678901A\0'
        data[165:178] = b'12345678901B\0'
        pairs = weapon.action.weapon_sounds(bytes(data), row)
        self.assertEqual(pairs, [(b'12345678901A\0', b'12345678901B\0')])
        data[177] = 1
        self.assertNotEqual(pairs, weapon.action.weapon_sounds(data, row))
        with self.assertRaises(ValueError):
            weapon.action.weapon_sounds(data, {'weapons': [[1, 25, 177]]})

    def test_missing_hook(self):
        report = {'events': [], 'other': 0}
        with self.assertRaises(ValueError):
            weapon.empty_total([{'native': {'empty': report}, 'shadow': {'empty': None}}])
        with self.assertRaises(ValueError):
            weapon.empty_total([{'native': {'empty': report}, 'shadow': {'empty': {}}}])

    def test_slot_order(self):
        first = '[io] READ  "C:\\SAVES\\Save0000.MiB"\n'
        second = first.replace('0000', '0001')
        click = '[script] +2.28s click (496, 120)\n'
        log = ('[script] +0.58s click (200, 145)\n' + first + second + (click+second)*2
               + '[script] +11.80s keydown UP (0x26)\n')
        self.assertEqual(weapon.load_trace(log, True, False), log)
        for bad in [log.replace('120', '80'), log.replace('0001', '0000'), log+first,
                    log.replace(second, '', 1), log.replace('READ', 'WRITE', 1)]:
            with self.assertRaises(ValueError):
                weapon.load_trace(bad, True, False)

    def test_store_receipt(self):
        # The first 128 bytes precede the first fill. Exercise the second fill.
        payload = bytes(128+130*1024+9) + b'\x13\0\0\0' + bytes(range(50))
        start = len(payload)-54
        layout = {'weapons': [[0, start, len(payload), 19]]}
        output = '[io] WRITE "C:\\SAVES\\Save0001.MiB"'
        line = '[openmib-store] offset=9 ammo=19 bytes=' + store.fingerprint(payload[start:])
        summary = '[openmib-store] summary mode=native records=1 fields=8 fallback=0 mismatches=0'
        log = '\n'.join([output,line,summary])
        events = store.read(log, 'native', 'ny_again')
        self.assertEqual(events, [line])
        store.match(events, payload, layout)
        for bad in [log.replace('0001','0000'), log.replace('fields=8','fields=7'),
                    log.replace('fallback=0','fallback=1'), log.replace('mismatches=0','mismatches=1'),
                    log.replace('mode=native','mode=shadow'), log.replace(output,output+'\n[io] READ "other"'),
                    log+log, log.replace(line,''), summary]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                store.read(bad, 'native', 'ny_again')
        for bad in [log.replace('offset=9','offset=10'),log.replace('ammo=19','ammo=18'),
                    log.replace('bytes=', 'bytes=0')]:
            with self.assertRaises(ValueError):
                store.match(store.read(bad,'native','ny_again'), payload, layout)
        for bad in [payload[:-1], payload[:-1]+b'!', bytes(len(payload))]:
            with self.assertRaises(ValueError):
                store.match(events, bad, layout)
        with self.assertRaises(ValueError):
            store.read(log,'native','ny_second_load')

    def test_require_writes(self):
        no_op = '[openmib-store] summary mode=shadow records=0 fields=0 fallback=0 mismatches=0'
        self.assertEqual(store.read(no_op,'shadow','saveload_load'), [])
        self.assertIsNone(store.read('','native','saveload_save'))
        no_records = dict(shadow={},native={})
        self.assertIsNone(store.summary([no_records]))
        with self.assertRaises(ValueError):
            store.summary([no_records], True)
        pair = {m:{'stores':['first','second']} for m in replay.MODES}
        self.assertEqual(store.summary([pair]), {'records_per_mode': 2, 'fields_per_mode': 16,
                                                'bytes_per_mode': 108})
        with self.assertRaises(ValueError):
            store.summary([pair, no_records])
        pair['native']['stores'].reverse()
        with self.assertRaises(ValueError):
            store.summary([pair])

    def test_protect_input_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            replay.slot(root).parent.mkdir(parents=True)
            replay.slot(root).write_bytes(b'old')
            replay.slot(root, 1).write_bytes(b'new')
            self.assertEqual(weapon.check_slots(root, [b'old'], 2), b'new')
            with self.assertRaises(ValueError):
                weapon.check_slots(root, [b'changed'], 2)
            with self.assertRaises(ValueError):
                weapon.check_slots(root, [b'old', b'changed'], 2)
            with self.assertRaises(ValueError):
                weapon.check_slots(root, [b'old', b'new', b'extra'], 2)
            replay.slot(root, 2).write_bytes(b'extra')
            with self.assertRaises(ValueError):
                weapon.check_slots(root, [b'old'], 2)


if __name__ == '__main__':
    unittest.main()
