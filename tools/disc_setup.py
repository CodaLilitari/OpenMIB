"""Read a supported local PC disc without mounting it or running its installers."""
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Callable
from zipfile import ZipFile

from media_common import EDITIONS, ROOT, external, key_for, plain, require, sha

RECIPES = json.loads((ROOT / 'data/setup.json').read_bytes())['editions']
ROOT_FILES = {'mib.exe', 'mib.ini', 'mib.bin', 'mib.pal'}
DRIVERS = {'rwl21.dll', 'rwdl8d21.dll'}
DRIVER_DIRS = {r['drivers'].lower() for r in RECIPES.values()}
TYPES = {'data': {'.mib', '.bin'}, 'art': {'.bmp', '.cea', '.cem', '.rwh', '.rwv', '.rwx'},
         'audio': {'.wav'}, 'movies': {'.avi'}}
IMAGES = {'.iso', '.bin', '.img'}
MAX_IMAGE = 900 * 1024 * 1024
MAX_ASSET = 32 * 1024 * 1024
MAX_FILES = 5200
BLOCK = 2048


@dataclass(frozen=True)
class File:
    size: int
    read: Callable[[], bytes]


def selected(path):
    """Only PC runtime inputs. Never copy the setup program or auxiliary development files."""
    root, sep, name = path.lower().partition('/')
    if not sep:
        return root in ROOT_FILES | DRIVERS
    if root in DRIVER_DIRS:
        return name in DRIVERS
    return root in TYPES and Path(name).suffix in TYPES[root]


def wanted_folder(path):
    root = path.lower().split('/')[0]
    return root in TYPES or path.lower() in DRIVER_DIRS


def record(table, name, item):
    if not selected(name):
        return
    key = name.lower()
    root, sep, rest = key.partition('/')
    if root in DRIVER_DIRS:
        key_for(rest)
    else:
        key_for(key)
    require(not any(re.fullmatch(r'(?:aux|con|nul|prn|com[0-9]|lpt[0-9])(?:\..*)?', component)
                    for component in key.split('/')), 'Unsupported device name in disc path')
    require(key not in table, f'Duplicate disc path {key}')
    require(len(table) < MAX_FILES and 0 < item.size <= MAX_ASSET, 'Unsupported file count or size')
    table[key] = item


def read_folder(root):
    table = {}

    def visit(folder, path, depth):
        require(depth <= 4, 'Unexpected disc directory depth')
        for file in folder.iterdir():
            name = path + file.name
            if not selected(name) and not wanted_folder(name):
                continue
            plain(file)
            if file.is_dir() and wanted_folder(name):
                visit(file, name + '/', depth + 1)
            elif selected(name):
                require(file.is_file(), f'Expected a regular file for {name}')
                record(table, name, File(file.stat().st_size, file.read_bytes))
    visit(plain(root), '', 0)
    return table


class Joliet:
    """Read the contiguous extents used by these discs. No writes, OS mounts or shell tools."""

    def __init__(self, stream):
        self.stream = stream
        size = stream.seek(0, os.SEEK_END)
        require(20 * BLOCK <= size <= MAX_IMAGE, 'Unexpected CD image size')
        stream.seek(0)
        header = stream.read(20 * 2352)
        formats = [(stride, skip) for stride, skip in ((2048, 0), (2352, 16), (2352, 24))
                   if size % stride == 0 and
                   header[16*stride+skip:16*stride+skip+7] == b'\1CD001\1']
        require(len(formats) == 1, 'Expected an ISO or raw 2352-byte sector CD image')
        self.stride, self.skip = formats[0]
        self.blocks = size // self.stride
        self.seen = set()
        for block in range(16, min(self.blocks, 48)):
            desc = self.get(block, BLOCK)
            require(desc[1:7] == b'CD001\1', 'Unexpected volume descriptor')
            if desc[0] == 255:
                break
            if desc[0] == 2 and desc[88:91] in (b'%/@', b'%/C', b'%/E'):
                count = self.number(desc, 80, 4)
                require(18 < count <= self.blocks and self.number(desc, 128, 2) == BLOCK,
                        'Unsupported CD geometry')
                self.blocks = count
                self.root = self.extent(desc[156:190])
                return
        raise ValueError('Missing Joliet directory. Use the original PC disc or an intact copy of its files.')

    @staticmethod
    def number(data, pos, n):
        value = int.from_bytes(data[pos:pos+n], 'little')
        require(value == int.from_bytes(data[pos+n:pos+2*n], 'big'), 'Conflicting CD length fields')
        return value

    def extent(self, data):
        require(len(data) >= 34 and data[0] == len(data) and not data[1] and
                not (data[25] & 0x80) and not data[26] and not data[27],
                'Unsupported CD extent')
        sector, size = (self.number(data, i, 4) for i in (2, 10))
        require(sector < self.blocks and size <= (self.blocks-sector) * BLOCK, 'CD extent outside image')
        return sector, size

    def get(self, sector, size):
        count = (size + BLOCK - 1) // BLOCK
        require(0 <= sector and 0 < size <= MAX_ASSET and sector+count <= self.blocks,
                'CD read outside volume')
        self.stream.seek(sector * self.stride)
        data = self.stream.read(count * self.stride)
        require(len(data) == count * self.stride, 'Incomplete CD image')
        if not self.skip:
            return data[:size]
        view = memoryview(data)
        return b''.join(view[i+self.skip:i+self.skip+BLOCK]
                        for i in range(0, len(view), self.stride))[:size]

    def collect(self):
        table = {}

        def visit(start, length, prefix, depth):
            require(depth <= 4 and len(self.seen) < 128 and start not in self.seen and
                    0 < length <= 2**21, 'Invalid CD directory tree')
            self.seen.add(start)
            data = self.get(start, length)
            pos = 0
            while pos < length:
                n = data[pos]
                if n == 0:
                    pos += BLOCK - pos % BLOCK
                    continue
                require(34 <= n <= min(length-pos, BLOCK-pos % BLOCK), 'Invalid directory record length')
                entry = data[pos:pos+n]
                pos += n
                m = entry[32]
                require(0 < m <= n-33, 'Truncated disc filename')
                if m == 1 and entry[33] in (0, 1):
                    continue
                name = entry[33:33+m].decode('utf-16-be').removesuffix(';1')
                require(name not in ('', '.', '..') and not any(c in name for c in '/\\:\0'),
                        'Invalid CD filename')
                path = prefix + name
                if entry[25] & 2:
                    if wanted_folder(path):
                        visit(*self.extent(entry), path + '/', depth + 1)
                elif selected(path):
                    start_at, size = self.extent(entry)
                    record(table, path, File(size, lambda a=start_at, b=size: self.get(a, b)))
        visit(*self.root, '', 0)
        return table


def cue_image(cue):
    """Accept a single local data track at sector zero, never an arbitrary path."""
    require(cue.stat().st_size <= 65536, 'Unexpected CUE size')
    lines = [line.strip() for line in cue.read_text(encoding='utf-8-sig').splitlines()
             if line.strip() and not line.lstrip().upper().startswith('REM ')]
    require(len(lines) == 3 and re.fullmatch(r'TRACK\s+01\s+MODE(?:1/(?:2048|2352)|2/2352)', lines[1], re.I)
            and re.fullmatch(r'INDEX\s+01\s+00:00:00', lines[2], re.I),
            'Select a single data track beginning at 00:00:00, or choose the raw image directly.')
    match = re.fullmatch(r'FILE\s+(?:"([^"]+)"|(\S+))\s+BINARY', lines[0], re.I)
    require(match, 'Invalid CUE file record')
    name = match[1] or match[2]
    require(not any(c in name for c in '/\\:\0') and Path(name).suffix.lower() in IMAGES,
            'Place the matching image next to the CUE.')
    return plain(cue.with_name(name))


@contextmanager
def disc(source, temporary=None):
    source = plain(Path(source))
    if source.is_dir():
        yield read_folder(source)
        return
    require(source.is_file(), 'Select a game disc root or a supported image.')
    if source.suffix.lower() == '.cue':
        source = cue_image(source)
    if source.suffix.lower() == '.zip':
        require(source.stat().st_size <= MAX_IMAGE, 'Unexpected ZIP size')
        with ZipFile(source) as archive, tempfile.TemporaryFile(dir=temporary) as image:
            members = [m for m in archive.infolist() if not m.is_dir() and
                       Path(m.filename).suffix.lower() in IMAGES and 20*BLOCK <= m.file_size <= MAX_IMAGE]
            require(len(members) == 1, 'Choose a ZIP with one ISO, IMG or BIN inside.')
            with archive.open(members[0]) as packed:
                shutil.copyfileobj(packed, image, 1024 * 1024)
            require(image.tell() == members[0].file_size, 'Incomplete ZIP member')
            yield Joliet(image).collect()
    else:
        require(source.suffix.lower() in IMAGES, 'Choose ISO, IMG, BIN, CUE, ZIP or a folder.')
        with source.open('rb') as image:
            yield Joliet(image).collect()


def identify(table):
    require('mib.exe' in table, 'Missing MiB.exe. Select the root of the PC disc.')
    exe = sha(table['mib.exe'].read())
    ed = next((k for k, row in EDITIONS.items() if row['files']['mib.exe'] == exe), None)
    require(ed, 'Unsupported disc. Use the unmodified UK English or Italian PC 1.00 edition.')
    files = {key: value for key, value in table.items() if key.split('/')[0] not in DRIVER_DIRS}
    for name in DRIVERS:
        official = RECIPES[ed]['drivers'].lower() + '/' + name
        if official in table:
            files[name] = table[official]
        require(name in files, f'Missing {name}. Select the complete PC disc.')
    return ed, files


def group(key):
    return key.split('/')[0] if '/' in key else 'base'


def group_hash(hashes):
    return sha(''.join(key + '\0' + hashes[key] + '\n' for key in sorted(hashes)).encode('ascii'))


def check_sizes(ed, files):
    for g, expected in RECIPES[ed]['groups'].items():
        sizes = [item.size for key, item in files.items() if group(key) == g]
        require((len(sizes), sum(sizes)) == (expected['count'], expected['size']),
                f'Incomplete {g} files. Expected {expected["count"]} for {RECIPES[ed]["title"]}, '
                f'found {len(sizes)}. Check the original disc.')


def installed_name(key):
    # Preserve the reference's top-level names even on a case-sensitive host.
    if '/' in key:
        first, rest = key.split('/', 1)
        return first.capitalize() + '/' + rest
    return {'mib.exe': 'MiB.exe', 'mib.pal': 'MiB.pal', 'mib.bin': 'MiB.bin', 'mib.ini': 'MiB.ini'}.get(
        key, key.upper())


def verify_table(ed, files, output=None, progress=print):
    check_sizes(ed, files)
    hashes = {}
    total = sum(item.size for item in files.values())
    done = 0
    for g, expected in RECIPES[ed]['groups'].items():
        current = {}
        for key, item in sorted(files.items()):
            if group(key) != g:
                continue
            data = item.read()
            require(len(data) == item.size, f'Disc changed while reading {key}')
            value = sha(data)
            require(value == EDITIONS[ed]['files'].get(key, value), f'Wrong core file {key}')
            current[key] = value
            if output:
                path = output / installed_name(key)
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('xb') as dest:
                    dest.write(data)
            done += len(data)
            if len(current) % 100 == 0 or len(current) == expected['count'] or g == 'movies':
                progress(f'Checking {g}  {done*100//total}%')
        require(group_hash(current) == expected['sha256'],
                f'The {g} files do not match the {RECIPES[ed]["title"]} disc.')
        hashes[g] = expected['sha256']
    return hashes


def inspect(source, temporary=None):
    with disc(source, temporary) as table:
        ed, files = identify(table)
        check_sizes(ed, files)
        return ed


def extract(source, output, progress=print, expected=None):
    target = external(output, source)
    require(not target.exists() and target.parent.is_dir(), 'Disc extraction needs a new local directory.')
    with disc(source, target.parent) as table:
        ed, files = identify(table)
        require(expected in (None, ed), 'Selected disc changed edition.')
        progress('Detected ' + RECIPES[ed]['title'])
        check_sizes(ed, files)
        with tempfile.TemporaryDirectory(dir=target.parent, prefix='read-') as tmp:
            payload = Path(tmp) / 'game'
            payload.mkdir()
            verify_table(ed, files, payload, progress)
            payload.rename(target)
    return ed


def verify_install(game, ed, progress=print):
    found, files = identify(read_folder(game))
    require(found == ed, 'Installed edition mismatch')
    return verify_table(ed, files, progress=progress)
