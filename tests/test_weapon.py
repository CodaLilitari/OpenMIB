"""Game-free checks for the comparison runner."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import compare_weapon as weapon
import compare_replay as replay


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
