"""Compare pistol activations, two save slots and empty-trigger behavior on the fixed clock."""
import re
import sys

import compare_action as action
import compare_replay as replay
import file_trace
import save_evidence as save
import store_evidence
from shot_evidence import expect


def resume(press):
    pending = '' if press else '#'
    return f"""0.50 click 200 145
1.80 snap load_dialog
2.20 click 496 80
3.20 snap load_preview
3.60 click 496 80
11.50 snap after_load
11.80 keydown ALT
12.48 snap aimed
{pending}12.60 keydown UP
{pending}12.73 keyup UP
12.86 snap pressed
13.55 snap settled
13.80 keyup ALT
14.60 snap released
14.80 tap F10
15.90 snap save_dialog
17.60 click 496 120
18.70 click 496 120
19.90 type AGAIN
21.50 tap ENTER
23.30 snap after_save
23.90 quit
""".encode('ascii')


SCHEDULES = {
    'ny_resume': resume(False),
    'ny_again': resume(True),
    'ny_second_load': b"""0.50 click 200 145
1.80 snap load_dialog
2.20 click 496 120
3.20 snap load_preview
3.60 click 496 120
11.50 snap after_load
11.80 keydown UP
12.80 keyup UP
13.10 snap after_load_walk
13.80 quit
""",
    'ny_empty': b"""0.50 click 200 82
8.60 snap arrival
9.00 tap HOME
10.50 keydown ALT
11.18 snap aim
11.30 keydown UP
12.90 snap start
20.10 snap progress
39.30 keyup UP
39.70 snap settled
40.10 keydown UP
40.45 keyup UP
41.00 snap last
41.40 keyup ALT
42.00 snap after
42.50 tap F10
43.60 snap save_dialog
45.30 click 496 80
46.40 click 496 80
47.60 type END
49.20 tap ENTER
51.00 snap after_save
51.60 quit
""",
}


def activations(log, mode, phase):
    """Verify every event before comparing the two observed ABI fingerprints."""
    lines = log.splitlines()
    events = [(pos, line) for pos, line in enumerate(lines) if line.startswith('[openmib-use]')]
    count = {'ny_fire': 1, 'ny_again': 1, 'ny_empty': 20}.get(phase, 0)
    expect(len(events) == count+1 and events[-1][1] ==
           f'[openmib-use] summary mode={mode} handled={count} fallback=0 mismatches=0',
           f'{phase}: missing weapon hook, extra calls, fallback or mismatch')
    if not count:
        return []
    up = [i for i, line in enumerate(lines)
          if re.match(r'^\[script\] \+\d+\.\d+s keydown UP ', line)]
    snap = 'settled' if count == 20 else 'pressed'
    end = [i for i, line in enumerate(lines) if line.startswith(f'[snap] {snap} ->')]
    expect(len(up) == (2 if count == 20 else 1) and len(end) == 1 and
           up[0] < events[0][0] <= events[-2][0] < end[0] and (count != 20 or end[0] < up[1]),
           'weapon use outside trigger window')
    tick, start = (220311, 19) if phase == 'ny_again' else (214131, 20)
    result = []
    for i, (_, line) in enumerate(events[:-1]):
        m = re.fullmatch(r'\[openmib-use\] tick=(\d+) before=(\d+) after=(\d+) '
                         r'effects=123 state=([0-9a-f]{16})', line)
        expect(m and tuple(map(int, m.groups()[:3])) == (tick+25960*i, start-i, start-i-1),
               'changed shot timing, ammunition or effect order')
        result.append({'tick': int(m[1]), 'before': int(m[2]), 'after': int(m[3]), 'state': m[4]})
    return result


def empty_key(original):
    # Use the first weapon's second sound field from the pinned level.
    _, _, _, _, sounds = original
    _, empty = sounds[0]
    return file_trace.fingerprint(empty)


def empty_checks(log, mode, phase, expected_sound):
    """Older action links omit the hook. A present hook must account for every call."""
    lines = log.splitlines()
    rows = [(n, line) for n, line in enumerate(lines) if line.startswith('[openmib-empty]')]
    if not rows:
        return None
    expected = []
    if phase == 'ny_empty':
        expected = [732151+1180*i for i in range(34)] + [788791+1180*i for i in range(6)]
    elif phase == 'dry':
        expected = [219131, 220311]
    other = {'ny_empty': 60, 'ny_fire': 3, 'ny_again': 3}.get(phase, 0)
    expect(len(rows) == len(expected)+1 and rows[-1][1] ==
           f'[openmib-empty] summary mode={mode} handled={len(expected)} other={other} fallback=0 mismatches=0',
           f'{phase}: missing or unexpected attack calls, fallback or mismatch')
    events = []
    for (_, line), tick in zip(rows, expected):
        m = re.fullmatch(rf'\[openmib-empty\] tick={tick} stages=123 flags=4 frame=4 '
                         r'sound=([0-9a-f]{16}) state=([0-9a-f]{16})', line)
        expect(m and m[1] == expected_sound, 'changed empty-trigger timing, order, flags, frame or sound')
        events.append({'tick': tick, 'sound': m[1], 'state': m[2]})
    if events:
        up = [i for i, line in enumerate(lines) if re.match(r'^\[script\] \+\d+\.\d+s keydown UP ', line)]

        def position(prefix):
            found = [i for i, line in enumerate(lines) if line.startswith(prefix)]
            expect(len(found) == 1, 'missing or repeated empty-trigger marker')
            return found[0]

        if phase == 'ny_empty':
            expect(len(up) == 2 and up[0] < position('[openmib-use] tick=707371 ') < rows[0][0] and
                   rows[33][0] < position('[snap] settled ->') < up[1] < rows[34][0] and
                   rows[39][0] < position('[snap] last ->') < rows[-1][0],
                   'empty checks crossed the last shot or the second press')
        else:
            expect(len(up) == 1 and up[0] < rows[0][0] < rows[1][0] <
                   position('[snap] pressed ->') < rows[-1][0], 'empty checks outside short press')
    return {'events': events, 'other': other}


def empty_total(pairs):
    present = set()
    total = 0
    for pair in pairs:
        observed = pair['native']['empty']
        expect(observed == pair['shadow']['empty'], 'different empty-trigger state')
        present.add(observed is not None)
        if observed is not None:
            total += len(observed['events'])
    expect(len(present) == 1, 'mixed instrumented and uninstrumented attack logs')
    return total if True in present else None


def check_slots(directory, inputs, count):
    expect(0 <= len(inputs) <= count and count in (1, 2), 'unexpected slot count')
    expected = [replay.slot(directory, i) for i in range(count)]
    expect(sorted(expected[0].parent.iterdir()) == expected and
           all(p.is_file() and not p.is_symlink() for p in expected), 'unexpected save directory')
    for path, data in zip(expected, inputs):
        expect(path.read_bytes() == data, 'input slot changed')
    return expected[-1].read_bytes()


def load_trace(log, second, press):
    """Require menu opens and the actual load of the selected slot in order."""
    keys = re.findall(r'^\[script\] \+\d+\.\d+s keydown (\w+)', log, re.M)
    expected = ['UP'] if second else ['ALT'] + (['UP'] if press else []) + ['F10', 'ENTER']
    clicks = re.findall(r'^\[script\] \+\d+\.\d+s click \((\d+), (\d+)\)', log, re.M)
    expected_clicks = [('200', '145')] + ([] if second else [('496', '80')]*2) + [('496', '120')]*2
    expect(keys == expected and clicks == expected_clicks, 'wrong reload or trigger input')
    events = re.findall(r'^\[io\] (READ|WRITE)\s+"([^"]+\.mib)"', log, re.M | re.I)
    read0 = ('READ', r'C:\SAVES\SAVE0000.MIB')
    read1 = ('READ', r'C:\SAVES\SAVE0001.MIB')
    order = [read0] + [read1]*3 if second else [read0]*4 + [('WRITE', read1[1])] + [read1]*2
    expect([(op, name.upper()) for op, name in events] == order, 'wrong slot or file order')
    return log if second else log.split('keydown F10', 1)[0]


def checked(pair):
    comparison = action.compare(pair)
    for key in ('state', 'checked', 'uses', 'inputs_sha256', 'changed_pixels'):
        expect(pair['shadow'].get(key) == pair['native'].get(key), f'different {key}')
    return {**pair, 'comparison': comparison}


def experiment(output, hosts, game, probe, ed, original, phase, sources, start, spent):
    """A new process reads the other build's previous outputs, never its own."""
    script = output / (phase + '.script')
    if hosts:
        script.write_bytes(SCHEDULES[phase])
    expect(script.read_bytes() == SCHEDULES[phase], 'changed follow-up schedule')
    second = phase == 'ny_second_load'
    held = phase == 'ny_empty'
    press = phase == 'ny_again'
    pair = {}
    for mode, other in [('shadow', 'native'), ('native', 'shadow')]:
        directory = output / (phase + '-' + mode)
        inputs = [replay.slot(source / (name + '-' + other), slot).read_bytes()
                  for source, name, slot in sources]
        if hosts:
            row = replay.run_one(hosts[mode], mode, phase, script, output, game, ed, slots=inputs)
        else:
            row = replay.read_one(mode, phase, output, ed)
        log = action.loadlog(directory)
        payload = check_slots(directory, inputs, 1 if held else 2)
        written, state = action.check_state(payload, probe, original, spent)
        if not second:
            store_evidence.match(row.get('stores'), payload, written)
        attempt = 'dry' if press and start == 20 else phase
        uses = activations(log, mode, attempt)
        row['empty'] = empty_checks(log, mode, attempt, empty_key(original))
        expect(start + len(uses) == spent, 'shot count disagrees with loaded and written inventory')
        if held:
            detail = action.check_log(log, True, original[0], held=True)
        else:
            trace = load_trace(log, second, press)
            layout, _ = action.check_state(inputs[-1], probe, original, start)
            _, detail = save.load_ranges(trace, original[0], layout, slot=int(second))
            detail.update(action.assignments(log, [layout]))
            if second:
                cap = directory / 'cap'
                row['changed_pixels'] = replay.changed_pixels(cap/'after_load.ppm', cap/'after_load_walk.ppm')
                expect(row['changed_pixels'] > 1000, 'too little movement on second load')
        row.update(uses=uses, inputs_sha256=[replay.sha(x) for x in inputs], checked=detail, state=state)
        pair[mode] = row
    return checked(pair)


def run(game, probe, root, hosts=None, load_script=None):
    result = action.run(game, probe, root, hosts, load_script)
    ed = result['edition']
    original = action.reference(game, probe, ed)
    data = result['phases']
    for name, group in data.items():
        for phase, pair in group.items():
            for mode in replay.MODES:
                directory = root / name / (phase + '-' + mode)
                check_slots(directory, [], 1)
                log = action.loadlog(directory)
                pair[mode]['uses'] = activations(log, mode, phase)
                pair[mode]['empty'] = empty_checks(log, mode, phase, empty_key(original))
            expect(pair['shadow']['uses'] == pair['native']['uses'], 'different first shot ABI')

    for name, phase, spent, source in (
            ('ny_empty', 'ny_empty', 20, None),
            ('ny_resume', 'ny_resume', 1, 'ny_fire'),
            ('ny_again', 'ny_again', 2, 'ny_fire'),
            ('dry_idle', 'ny_resume', 20, 'ny_empty'),
            ('dry_fire', 'ny_again', 20, 'ny_empty')):
        output = root / name
        if hosts:
            output.mkdir()
        sources = [(root/source, source, 0)] if source else []
        group = data[name] = {}
        start = 20 - data[source][source]['native']['state']['remaining'] if source else 0
        group[phase] = experiment(output, hosts, game, probe, ed, original, phase, sources, start, spent)
        if source:
            group['ny_second_load'] = experiment(output, hosts, game, probe, ed, original,
                                                  'ny_second_load', sources+[(output, phase, 1)], spent, spent)
    a, b = (data[k][k]['native']['frames'] for k in ('ny_resume', 'ny_again'))
    expect(all(a[k] == b[k] for k in ('load_dialog', 'load_preview', 'after_load', 'aimed'))
           and a['pressed'] != b['pressed'], 'missing second shot or changed pre-trigger frame')
    a, b = data['dry_idle']['ny_resume']['native'], data['dry_fire']['ny_again']['native']
    expect(a['state'] == b['state'] and a['frames'] == b['frames'] and
           a['mixer']['pcm']['order'] != b['mixer']['pcm']['order'], 'unexpected empty-trigger response')
    result['empty_checks_per_mode'] = empty_total(p for block in data.values() for p in block.values())
    result['weapon_writes'] = store_evidence.summary(p for block in data.values() for p in block.values())
    result['captures_compared'] = sum(p['comparison']['capture_count']
                                      for group in data.values() for p in group.values())
    result['activations_per_mode'] = sum(len(p['native']['uses'])
                                         for group in data.values() for p in group.values())
    return result


if __name__ == '__main__':
    try:
        action.main(run, __doc__, triggers=True)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        sys.exit('Weapon comparison: ' + str(exc))
