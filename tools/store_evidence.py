"""Match the optional settings writer to the actual bytes and locations of a saved game."""
import re

from file_trace import fingerprint
from shot_evidence import expect

PREFIX = '[openmib-store]'
SLOTS = {'saveload_save': 0, 'ny_idle': 0, 'ny_fire': 0, 'ny_empty': 0,
         'ny_resume': 1, 'ny_again': 1}


def read(log, mode, phase):
    lines = log.splitlines()
    events = [(i, line) for i, line in enumerate(lines) if line.startswith(PREFIX)]
    if not events:
        return None
    count = len(events)-1
    expect(events[-1][1] == f'{PREFIX} summary mode={mode} records={count} fields={8*count} '
           'fallback=0 mismatches=0', 'incomplete settings write or fallback')
    writes = [(i, line) for i, line in enumerate(lines)
              if re.match(r'^\[io\] WRITE\s+".+\.MiB"', line, re.I)]
    if phase not in SLOTS:
        expect(not writes and not count, 'unexpected weapon write during a read-only phase')
        return []
    slot = SLOTS[phase]
    expect(len(writes) == 1 and writes[0][1] == rf'[io] WRITE "C:\SAVES\Save{slot:04d}.MiB"'
           and count > 0 and writes[0][0] < events[0][0], 'missing or wrong saved slot')
    expect(not any(line.startswith('[io]') for line in lines[writes[0][0]+1:events[-2][0]]),
           'settings written outside the selected save')
    return [line for _, line in events[:-1]]


def match(events, payload, layout):
    if events is None:
        return
    # The 128-byte header precedes the first fill of the 130 KiB buffer.
    expected = []
    for row in layout['weapons']:
        at, ammo = row[1], row[3]
        offset = (at-128) % (130*1024)
        block = payload[at:at+54]
        expect(at >= 128 and len(block) == 54 and offset+54 <= 130*1024 and
               int.from_bytes(block[:4], 'little') == ammo, 'invalid saved settings interval')
        expected.append(f'{PREFIX} offset={offset} ammo={ammo} bytes={fingerprint(block)}')
    expect(events and events == expected, 'settings transfers disagree with the saved game')


def summary(pairs, required=False):
    pairs = list(pairs)
    rows = [pair[mode] for pair in pairs for mode in ('shadow', 'native')]
    if not required and not any('stores' in row for row in rows):
        return None
    expect(rows and all('stores' in row for row in rows), 'missing or mixed settings writers')
    expect(all(pair['shadow']['stores'] == pair['native']['stores'] for pair in pairs),
           'shadow and native write observations differ')
    count = sum(len(pair['native']['stores']) for pair in pairs)
    expect(count, 'no settings written')
    return {'records_per_mode': count, 'fields_per_mode': count*8, 'bytes_per_mode': count*54}
