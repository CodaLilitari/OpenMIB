"""Build a single, game-free Windows setup program. The offline kit is for local reuse."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import zlib

import updates
from media_common import ROOT, external, plain, require
from prepare_windows import HIDE, digest, environment, prepare

# No discovery, working tree archive, binaries, game assets, build output or personal settings.
SOURCE = (
    'Setup.pyw', 'data/editions.json', 'data/setup.json', 'data/release.json',
    'include/openmib.h', 'include/openmib_media.h',
    'src/le.h', 'src/shot_internal.h', 'src/walk.h',
    'tools/media_host.c', 'tools/media_host.h', 'tools/guest_buffer.h', 'tools/weapon_guest.h',
    'tools/trace.c', 'tools/buffer_bridge.c', 'tools/inventory_bridge.c', 'tools/weapon_bridge.c',
    *('src/' + name + '.c' for name in (
        'index', 'bitmap', 'stream', 'shot', 'layout', 'scene', 'script', 'prefix', 'inventory',
        'file', 'media', 'movie', 'probe')),
    *('tools/' + name + '.py' for name in (
        'brand', 'launcher', 'first_run', 'disc_setup', 'build_windows', 'prepare_windows', 'updates', 'update_window', 'audition',
        'play_media', 'link_media', 'media_common', 'hd_audio', 'hd_textures', 'texture_catalog')),
)


def payload(dest, release=None):
    if release is not None:
        updates.version(release)
        require(release != updates.DEVELOPMENT, 'Expected a release tag.')
    with ZipFile(dest, 'x') as archive:
        for name in SOURCE:
            raw = plain(ROOT / name).read_bytes()
            if release and name == 'data/release.json':
                raw = (json.dumps({'version': release}) + '\n').encode('ascii')
            require(len(raw) <= 256000 and '\0' not in raw.decode('utf8'), f'Expected text in {name}')
            entry = ZipInfo(name)
            entry.compress_type = ZIP_DEFLATED
            archive.writestr(entry, raw)
    with ZipFile(dest) as archive:
        require(tuple(archive.namelist()) == SOURCE and not archive.testzip(), 'Invalid launcher payload')


def icon(dest):
    """Encode the launcher's original Windows icon with no image dependencies."""
    from brand import mark
    def chunk(key, data):
        return struct.pack('>I', len(data)) + key + data + struct.pack('>I', zlib.crc32(key+data))

    sizes = (16, 32, 48, 64, 128)
    header = struct.pack('<HHH', 0, 1, len(sizes))
    offset = len(header) + 16 * len(sizes)
    pictures = b''
    for size in sizes:
        raw = bytearray()
        for row in mark(size):
            raw.append(0)
            for color in row:
                raw.extend(bytes.fromhex(color[1:] + 'ff') if color else bytes(4))
        data = (b'\x89PNG\r\n\x1a\n'
                + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
        header += struct.pack('<BBBBHHII', size, size, 0, 0, 1, 32, len(data), offset+len(pictures))
        pictures += data
    dest.write_bytes(header + pictures)


def binary(dest, work, release=None):
    compiler = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    refs = ('System', 'System.Windows.Forms', 'System.Web.Extensions',
            'System.IO.Compression', 'System.IO.Compression.FileSystem')
    payload(work / 'setup.zip', release)
    icon(work / 'openmib.ico')
    subprocess.run([compiler, '/target:winexe', '/nologo', '/noconfig', '/optimize+',
                    '/platform:x64', '/win32icon:openmib.ico', '/resource:setup.zip',
                    *('/reference:' + ref + '.dll' for ref in refs), '/out:' + str(dest),
                    ROOT / 'launcher/Bootstrap.cs'], check=True, cwd=work, timeout=90, creationflags=HIDE)


def release_asset(stage, release):
    """Only the self-extracting launcher and its checksum go in the public asset."""
    asset = stage / updates.ASSET
    with ZipFile(asset, 'x', compression=ZIP_DEFLATED) as archive:
        for filename in updates.MEMBERS:
            archive.write(stage / filename, filename)
    offer = updates.Offer(release, asset.stat().st_size, digest(asset))
    updates.unpack(asset.read_bytes(), offer)
    return offer


def package(dest, cache=None, release=None):
    require(os.name == 'nt', 'Build on 64-bit Windows.')
    target = external(dest, *([cache] if cache else []))
    require(not target.exists(), 'Use an empty destination name.')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='package-') as tmp:
        work = Path(tmp)
        stage = work / 'setup'
        stage.mkdir()
        exe = stage / 'OpenMIB.exe'
        binary(exe, work, release)
        updates.validate_launcher(exe.read_bytes(), release or updates.CURRENT)
        if cache:
            prepare(stage / 'kit', cache)
            # Exercise a real first run with a clean profile and networking disabled.
            subprocess.run([exe, '--check'], check=True, timeout=150, cwd=stage, creationflags=HIDE,
                           env={**environment(), 'LOCALAPPDATA': str(work / 'fresh')})
        (stage / 'OpenMIB.sha256').write_text(digest(exe) + '  OpenMIB.exe\n', encoding='ascii')
        if release:
            info = release_asset(stage, release)
            print(info.tag, updates.ASSET, info.size, info.digest)
        stage.rename(target)
    print('Windows launcher:', target / 'OpenMIB.exe')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--offline-cache', type=Path, help='privately include tools from a verified cache')
    parser.add_argument('--version', help='embed a release tag and build the updater ZIP')
    args = parser.parse_args()
    package(args.output, args.offline_cache, args.version)
