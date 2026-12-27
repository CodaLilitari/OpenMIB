"""Verify one New York pistol shot against an idle control and cross-load both saves."""
import argparse
import json
from pathlib import Path
import re
import sys

import compare_replay as replay
import cross_load
import file_trace
from media_common import external
import player_evidence
import save_evidence as save
import store_evidence
from shot_evidence import expect
import verify


def schedule(fire):
    pause = '' if fire else '#'
    return f"""0.50 click 200 82
8.60 snap arrival
9.00 tap HOME
10.500 keydown ALT
11.180 snap aimed
{pause}11.300 keydown UP
{pause}11.430 keyup UP
11.560 snap pressed
12.25 snap settled
12.50 keyup ALT
13.30 snap released
13.50 tap F10
14.60 snap save_dialog
16.30 click 496 80
17.40 click 496 80
18.60 type FIELD
20.20 tap ENTER
22.00 snap after_save
22.60 quit
""".encode('ascii')


def weapon_sounds(data, row):
    """Two fixed 13-byte fields, including padding. Never open names taken from a save."""
    result = []
    for start, at, end, *_ in row['weapons']:
        expect(0 < start < at and at+155 < end <= len(data), 'invalid weapon sound window')
        result.append((data[at+90:at+103], data[at+140:at+153]))
    return result


def reference(game, probe, ed):
    indexes, _, _, (blocks, _, _) = save.startup(game, probe, ed)
    files = verify.read_tree(game)
    pins = json.loads(verify.MANIFEST.read_bytes())[ed]['files']
    originals = []
    for name in ('data/newyork.mib', 'data/pistol.bin'):
        raw = files[name].read_bytes()
        expect(verify.digest(raw) == pins[name], 'changed New York or pistol source')
        row = verify.inspect_file(probe, name, raw, verify.inspect_payload(probe, name, raw))
        indexes[name] = row
        originals.append((save.icon_bodies(raw, row), [w[3:] for w in row['weapons']], weapon_sounds(raw, row)))
    (icons, weapons, sounds), (pistol, settings, pair) = originals
    expect(len(icons) == 30 and icons[:2] == pistol and len(weapons) == 10
           and weapons[:1] == settings and weapons[0][:2] == [20, 99], 'unexpected starting inventory')
    expect(sounds[:1] == pair and sounds[0][0] != sounds[0][1] and all(any(s) for s in sounds[0]),
           'unexpected starting pistol sounds')
    return indexes, blocks, icons, weapons, sounds


def check_ammo(weapons, actual, fired):
    expected = [list(w) for w in weapons]
    expect(0 <= fired <= expected[0][0], 'impossible shot count')
    expected[0][0] -= int(fired)
    expect(actual == expected, 'unexpected change in saved weapon settings')
    return actual[0][0]


def check_state(data, probe, reference, fire):
    indexes, blocks, icons, weapons, sounds = reference
    row, summary = save.inspect(probe, data)
    expect((summary['level'], summary['shot']) == ('NEWYORK', 1091), 'wrong saved location')
    player = player_evidence.read(data, row)
    matches = [k for k,v in blocks.items() if v == player['block']]
    expect(matches == ['agentjny'], 'wrong or ambiguous player')
    expect(save.icon_bodies(data, row) == icons, 'changed equipment or scene icons')
    expect(len(player['animations']) == 39 and len(player['block']) == 5434, 'changed player animation')
    expect(weapon_sounds(data, row) == sounds, 'changed weapon sounds in save')
    remaining = check_ammo(weapons, [w[3:] for w in row['weapons']], fire)
    summary.update(player=matches[0], animations=len(player['animations']), icons=len(icons),
                   weapons=len(weapons), remaining=remaining)
    return row, summary


def assignments(log, rows):
    counts = {'icons': file_trace.icon_fields(log, rows, True),
              'weapons': file_trace.weapon_fields(log, rows, True)}
    expect(counts == {'icons': 30, 'weapons': 10}, 'missing inventory transfers')
    return counts


def check_log(log, fire, indexes, *, held=False):
    keys = re.findall(r'^\[script\] \+\d+\.\d+s keydown (\w+)', log, re.M)
    expect(keys == ['HOME', 'ALT'] + ['UP'] * (2 if held else int(fire)) + ['F10', 'ENTER'],
           'incorrect action sequence')
    io = re.findall(r'^\[io\] (READ|WRITE)\s+"([^"]+\.mib)"', log, re.M | re.I)
    events = [(op, name.upper()) for op,name in io]
    expect(events == [('READ', r'C:\DATA\NEWYORK.MIB'), ('WRITE', r'C:\SAVES\SAVE0000.MIB'),
                      ('READ', r'C:\SAVES\SAVE0000.MIB'), ('READ', r'C:\SAVES\SAVE0000.MIB')],
           'wrong level or save sequence')
    order = file_trace.STARTUP
    result = file_trace.verify_groups(file_trace.parse(log), order, indexes)
    result.update(assignments(log, [indexes[name] for name in order]))
    return result


def compare(pair):
    for mode, row in pair.items():
        expect(row['timer'] and row['mixer'] and row['mixer'].get('cursor_queries')
               and row['mixer'].get('pcm') and row['copy'].get('inventory'),
               f'{mode} needs the fixed-sync cursor, mixer and inventory checks')
    result = replay.comparison(pair['shadow'], pair['native'])
    expect(replay.matched(result), 'shadow/native disagreement: ' + json.dumps(result))
    return result


def loadlog(directory):
    return (directory / 'host.log').read_text(encoding='utf8', errors='replace')


def trial(root, hosts, game, probe, ed, reference, phase, load_script):
    """A zero exit code alone is insufficient. Read the slot and both reloads."""
    fire = phase == 'ny_fire'
    output = root / phase
    script = output / (phase + '.script')
    load = output / 'saveload_load.script'
    if hosts:
        output.mkdir()
        script.write_bytes(schedule(fire))
        load.write_bytes(load_script)
    expect(script.read_bytes() == schedule(fire) and
           replay.sha(load.read_bytes()) == replay.SCRIPTS['saveload_load'], 'changed input schedule')
    results, snapshots = {}, {}
    for part in (phase, 'saveload_load'):
        pair = {}
        for mode in replay.MODES:
            directory = output / (part + '-' + mode)
            loading = part == 'saveload_load'
            source = snapshots['native' if mode == 'shadow' else 'shadow'] if loading else None
            if hosts:
                row = replay.run_one(hosts[mode], mode, part, load if loading else script,
                                     output, game, ed, source)
            else:
                row = replay.read_one(mode, part, output, ed, source)
            log = loadlog(directory)
            if loading:
                layout, state = check_state(source, probe, reference, fire)
                _, detail = save.load_ranges(log, reference[0], layout)
                detail.update(assignments(log, [layout]))
            else:
                snapshots[mode] = replay.slot(directory).read_bytes()
                layout, state = check_state(snapshots[mode], probe, reference, fire)
                store_evidence.match(row.get('stores'), snapshots[mode], layout)
                detail = check_log(log, fire, reference[0])
            row.update(checked=detail, state=state)
            pair[mode] = row
        result = compare(pair)
        expect(pair['native']['state'] == pair['shadow']['state'], 'save bytes differ')
        expect(pair['native']['checked'] == pair['shadow']['checked'], 'layout comparison differs')
        results[part] = {**pair, 'comparison': result}
    return results


def run(game, probe, root, hosts=None, load_script=None):
    ed = {'retail-en-1.00': 'en', 'retail-it-1.00': 'it'}[verify.verify(game, probe)['edition']]
    original = reference(game, probe, ed)
    if hosts:
        expect(replay.sha(load_script) == replay.SCRIPTS['saveload_load'], 'wrong load schedule')
        expect(hosts['shadow'].read_bytes() != hosts['native'].read_bytes(), 'identical hosts')
        root.mkdir(parents=True)
    data = {phase: trial(root, hosts, game, probe, ed, original, phase, load_script)
            for phase in replay.ACTIONS}
    a, b = (data[k][k]['native']['frames'] for k in ('ny_idle', 'ny_fire'))
    expect(a['arrival'] == b['arrival'] and a['aimed'] == b['aimed'] and a['pressed'] != b['pressed'],
           'missing on-screen action or different pre-action state')
    result = {'edition': ed, 'phases': data, 'captures_compared': sum(
        x['comparison']['capture_count'] for block in data.values() for x in block.values())}
    result['weapon_writes'] = store_evidence.summary(p for block in data.values() for p in block.values())
    if hosts:
        result['hosts'] = {k: replay.sha(v.read_bytes()) for k, v in hosts.items()}
    return result


def main(compare_run=run, description=__doc__, *, triggers=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--game-dir', type=Path, required=True)
    parser.add_argument('--probe', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--shadow-bin', type=Path)
    parser.add_argument('--native-bin', type=Path)
    parser.add_argument('--load-script', type=Path)
    parser.add_argument('--recheck', action='store_true')
    parser.add_argument('--require-writes', action='store_true', help='verify saved weapon transfers')
    if triggers:
        parser.add_argument('--require-triggers', action='store_true', help='verify empty-trigger calls')
    args = parser.parse_args()
    game = args.game_dir.resolve(strict=True)
    root = external(args.out, game)
    hosts = load = None
    if args.recheck:
        if args.shadow_bin or args.native_bin or args.load_script:
            parser.error('--recheck reads the saved captures, traces, scripts and slots')
    else:
        if not args.shadow_bin or not args.native_bin or not args.load_script:
            parser.error('supply --shadow-bin, --native-bin and --load-script for a new run')
        hosts = {mode: getattr(args, mode+'_bin').resolve(strict=True) for mode in replay.MODES}
        load = args.load_script.read_bytes()
    result = compare_run(game, args.probe.resolve(strict=True), root, hosts, load)
    expect(not args.require_writes or result['weapon_writes'], 'missing settings writer')
    if triggers and args.require_triggers:
        expect(result['empty_checks_per_mode'] == 42, 'missing empty-trigger checks')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError) as exc:
        sys.exit('Action comparison: ' + str(exc))
