"""Prepare the pinned, game-free tools for the Windows launcher."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
import urllib.request
from zipfile import ZipFile

from media_common import ROOT, external, plain, require

HIDE = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
RECIPE = ROOT / 'data/setup.json'
PACKAGES = json.loads(RECIPE.read_bytes())['packages']
VERSION = hashlib.sha256(RECIPE.read_bytes()).hexdigest()


def digest(path):
    value = hashlib.sha256()
    with plain(path).open('rb') as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(part)
    return value.hexdigest()


def download(info, cache, online):
    """Only fetch pinned tools. This function never takes a game path."""
    name = info['file']
    target = cache / name
    if target.exists():
        require(plain(target).stat().st_size == info['size'] and digest(target) == info['sha256'],
                f'Wrong cached file. Move {target} aside and try again.')
        return target
    require(online, f'Missing {name}. Allow tool downloads or supply the complete cache.')
    require(info['url'].startswith('https://'), 'expected HTTPS tool download')
    with tempfile.TemporaryDirectory(dir=cache) as folder:
        pending = Path(folder) / 'download'
        with urllib.request.urlopen(info['url'], timeout=90) as stream, pending.open('xb') as out:
            require(stream.url.startswith('https://'), 'unexpected tool download redirect')
            while part := stream.read(1024 * 1024):
                require(out.tell() + len(part) <= info['size'], f'{name} is larger than expected')
                out.write(part)
        require(pending.stat().st_size == info['size'] and digest(pending) == info['sha256'],
                f'{name} does not match the pinned build. Check your connection and recipe version.')
        pending.replace(target)
    return target


def selected(key, name):
    """Map a verified archive member to a file under the tool root."""
    if key in ('reference', 'pcrecomp'):
        if name in ('LICENSE', 'NOTICE', 'LICENSE-MIT', 'LICENSE-ADDENDUM.md', 'CONTRIBUTORS.md'):
            return key + '/' + name
        if key == 'reference':
            if (name.startswith(('data/', 'src/runtime/', 'tools/')) or
                    name in ('run_lift.py', 'requirements.txt', 'build-linux.sh')):
                return key + '/' + name
        elif name.startswith(('LICENSES/', 'runtime/')) or name.startswith('tools/') and name.endswith('.py'):
            return key + '/' + name
    elif key in ('sdl', 'fonts', 'ffmpeg'):
        target = name.removeprefix('x86_64-w64-mingw32/')
        if target.startswith(('include/', 'bin/', 'lib/')) and target.lower().endswith(('.h', '.dll', '.dll.a')):
            return key + '/' + target
        if any(s in name.lower() for s in ('license', 'copying', 'readme', 'notice')):
            return key + '/' + name
    elif key == 'zlib':
        if '/' not in name and (name.endswith(('.h', '.c')) or name in ('LICENSE', 'README')):
            return key + '/' + name
    else:
        require(PACKAGES[key]['file'].endswith('.whl'), 'unknown tool format')
        return 'python/Lib/site-packages/' + name
    return None


def unpack(key, archive, output):
    if key in ('compiler', 'python'):
        # Windows ships libarchive. Unpack the SFX as data, never launch it.
        tar = Path(os.environ['SystemRoot']) / 'System32/tar.exe'
        subprocess.run([tar, '-xf', archive, '-C', output], check=True, timeout=600, creationflags=HIDE)
        return
    with ZipFile(archive) as package:
        for member in package.infolist():
            if member.is_dir():
                continue
            name = member.filename
            if not archive.name.endswith('.whl'):
                name = name.split('/', 1)[1]
            relative = selected(key, name)
            if relative:
                require(not PurePosixPath(relative).is_absolute() and '\\' not in relative and
                        ':' not in relative and '..' not in relative.split('/'), 'unexpected package path')
                destination = output / relative
                destination.parent.mkdir(exist_ok=True, parents=True)
                with package.open(member) as source, destination.open('xb') as sink:
                    shutil.copyfileobj(source, sink)


def environment():
    env = {k: v for k, v in os.environ.items() if k.upper() not in (
        'PYTHONHOME', 'PYTHONPATH', 'TCL_LIBRARY', 'TK_LIBRARY', 'PCRECOMP', 'OPENMIB_MEDIA',
        'GCC_EXEC_PREFIX', 'CPATH', 'C_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH', 'LIBRARY_PATH',
        'COMPILER_PATH', 'GCC_COMPARE_DEBUG')}
    env.update(PYTHONUTF8='1', PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1',
               OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
    return env


def check(sdk):
    test = ('import tkinter, pefile, capstone, numpy, soxr, PIL.Image; '
            'assert capstone.__version__ == "5.0.7"; '
            'print(tkinter.Tcl().eval("info patchlevel"))')
    env = environment()
    subprocess.run([sdk / 'python/python.exe', '-I', '-B', '-c', test],
                   cwd=sdk, env=env, check=True, timeout=60, creationflags=HIDE)
    target = subprocess.check_output([sdk / 'w64devkit/bin/gcc.exe', '-dumpmachine'],
                                     cwd=sdk, env=env, text=True, timeout=25, creationflags=HIDE).strip()
    require(target == 'x86_64-w64-mingw32', 'expected the 64-bit compiler')
    for path in ('reference/run_lift.py', 'pcrecomp/tools/lift/drive32.py',
                 'fonts/bin/SDL2_ttf.dll', 'sdl/bin/SDL2.dll', 'zlib/zlib.h',
                 'ffmpeg/include/libavformat/avformat.h'):
        require(plain(sdk / path).is_file(), f'tool missing: {path}')


def ready(sdk):
    marker = sdk / 'ready.txt'
    return marker.is_file() and plain(marker).read_text(encoding='ascii').strip() == VERSION


def prepare(dest, cache, online=False, progress=print):
    output = external(dest)
    cache = external(cache)
    if ready(output):
        check(output)
        return output
    require(not output.exists(), f'Use a fresh tool folder. {output} is already present.')
    output.parent.mkdir(exist_ok=True, parents=True)
    cache.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.prepare-') as stage:
        pending = Path(stage) / 'sdk'
        pending.mkdir()
        for i, (key, info) in enumerate(PACKAGES.items(), 1):
            progress(f'Preparing {key} ({i}/{len(PACKAGES)})')
            unpack(key, download(info, cache, online), pending)
        check(pending)
        (pending / 'ready.txt').write_text(VERSION + '\n', encoding='ascii')
        pending.rename(output)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dest', type=Path, required=True)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--download', action='store_true', help='allow the pinned tool downloads')
    args = parser.parse_args()
    prepare(args.dest, args.cache, args.download)
