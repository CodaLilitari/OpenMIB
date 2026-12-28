"""First-run installer, local pack manager and player for OpenMIB on Windows."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import build_windows
import disc_setup
import hd_audio
import hd_textures
from media_common import external, plain, reference_matches, require
from play_media import check_drivers, plan, verify_bank
from prepare_windows import VERSION, digest, environment
import texture_catalog
import updates

TITLES = {ed: row['title'] for ed, row in disc_setup.RECIPES.items()}
PACKS = {'studio': 'audio', 'pages': 'textures', 'custom': 'textures', 'restored': 'audio'}
PLAYER = 'OpenMIB-Player.exe'
PROBE = 'openmib-probe.exe'
HIDE = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def default_home():
    return Path(os.environ.get('LOCALAPPDATA', Path.home() / '.local/share')) / 'OpenMIB'


def read_record(path):
    require(plain(path).stat().st_size <= 65536, 'Invalid installation record')
    return json.loads(path.read_bytes())


def atomic(path, data):
    """Complete the write before changing the current selection."""
    with tempfile.TemporaryDirectory(dir=path.parent, prefix='commit-') as work:
        pending = Path(work) / 'record'
        pending.write_text(json.dumps(data, indent=2) + '\n', encoding='utf8')
        pending.replace(path)


def generation(parent, key):
    require(type(key) is str and re.fullmatch(r'[0-9]{16,21}', key), 'Invalid installation number')
    return plain(parent / key)


def current(home, ed):
    require(ed in TITLES, 'Select an installed edition.')
    root = home / ed
    pointer = root / 'current.json'
    if not pointer.is_file():
        return None
    key = read_record(pointer)['current']
    folder = generation(plain(root), key)
    record = read_record(folder / 'ready.json')
    require(record['edition'] == ed and record['version'] == 1, 'Wrong installation')
    return folder, record


def snapshot(home):
    result = {}
    for ed in TITLES:
        try:
            row = current(home, ed)
            if row:
                base, info = row
                result[ed] = {'ready': True, 'packs': sorted(info['packs']),
                              'counts': {key: row['count'] for key, row in info['packs'].items()},
                              'previous': bool(read_record(base.parent / 'current.json').get('previous')),
                              'recipe': info['recipe'] == VERSION}
        except (OSError, ValueError, TypeError, KeyError):
            result[ed] = {'ready': False, 'packs': []}
    return result


@contextmanager
def exclusive(home):
    """The OS releases the advisory lock even if setup is interrupted."""
    home.mkdir(parents=True, exist_ok=True)
    with (home / 'session.lock').open('a+b') as fp:
        fp.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fp, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('Close the running game or other OpenMIB setup first.') from exc
        yield


def player_files(folder):
    files = {item.name: digest(item) for item in plain(folder).iterdir() if plain(item).is_file()}
    require(PLAYER in files and PROBE in files, 'Missing player or probe.')
    return files


def check_player(base, info):
    player = base / 'player'
    require(player_files(player) == info['player'], 'Changed player files. Rebuild from your disc.')
    exe = player / PLAYER
    result = subprocess.check_output([exe, '--openmib-media-info'], cwd=player, env=environment(),
                                     timeout=25, creationflags=HIDE, text=True).strip()
    require(result == 'OpenMIB 1 ' + info['edition'], 'Player edition mismatch.')
    return exe


def pack_path(base, info, key):
    if key not in PACKS:
        return None
    require(key in info['packs'], f'Build the {key} pack first.')
    entry = info['packs'][key]
    path = generation(plain(base / 'packs'), entry['id'])
    require(digest(path / 'pack.json') == entry['sha256'], 'Changed pack manifest. Rebuild this pack.')
    return path


def check(base, info, progress):
    check_player(base, info)
    ed = info['edition']
    game = plain(base / 'game')
    disc_setup.verify_install(game, ed, progress)
    for name in info['packs']:
        require(name in PACKS, 'Unknown installed pack')
        progress(f'Verifying {name}')
        path = pack_path(base, info, name)
        count = sum(1 for _ in verify_bank(game, ed, path, PACKS[name]))
        require(count == info['packs'][name]['count'], 'Incomplete media pack')


def build_pack(base, info, key, source, progress):
    require(key in PACKS, 'Unknown pack recipe')
    ed = info['edition']
    game = base / 'game'
    folder = base / 'packs'
    folder.mkdir(exist_ok=True)
    plain(folder)
    with tempfile.TemporaryDirectory(dir=folder, prefix='cook-') as tmp:
        output = Path(tmp) / 'payload'
        if key in ('pages', 'custom'):
            incoming = None
            if key == 'custom':
                require(source and (source / 'Art').is_dir(), 'Choose a folder containing Art.')
                incoming = source
            pack = hd_textures.build(game, incoming, output, base/'player'/PROBE,
                                     auto_pages=True, progress=progress)
            automatic = sum(v.get('processing') == 'filtered-2x' for v in pack['entries'].values())
            if incoming:
                require(len(pack['entries']) > automatic, 'No custom replacements were found.')
            else:
                require(automatic == 269, 'Incomplete 3D page pack')
        else:
            masters = None
            if key == 'restored':
                require(source and plain(source).is_dir(), 'Choose the folder of local WAV masters.')
                masters = source
            pack = hd_audio.build(game, output, masters, progress=progress)
            used = sum(v['processing'] == 'master' for v in pack['entries'].values())
            require(not masters or used > 0, 'No matching masters for this edition.')
            if masters:
                progress(f'Used {used} local masters, resampled all other clips')
            require(len(pack['entries']) == disc_setup.RECIPES[ed]['groups']['audio']['count'],
                    'Incomplete audio pack')
        progress(f'Checking the {key} pack')
        count = sum(1 for _ in verify_bank(game, ed, output, PACKS[key]))
        require(count == len(pack['entries']), 'Pack verification failed.')
        record = {'id': str(time.time_ns()), 'sha256': digest(output/'pack.json'), 'count': count}
        output.rename(folder / record['id'])
        info['packs'][key] = record
        progress(f'Verified {count} {key} entries')


def check_save_path(exe, game, saves):
    """Ask the actual Windows overlay where a write would go. Never open the slot."""
    require(all(p.name.lower() not in ('audio', 'art') for p in saves.iterdir()),
            'Remove loose Audio or Art overrides from the save folder first.')
    result = subprocess.check_output([exe, '--openmib-save-path', game, saves], cwd=exe.parent,
                                     env=environment(), timeout=25, creationflags=HIDE)
    actual = Path(result.decode('utf8').strip())
    expected = plain(saves / 'SAVES') / 'Save0000.MiB'
    require(actual == expected, 'Player could not isolate saves. Rebuild from the original disc.')


def launch(base, info, saves, options, log, test=False):
    ed = info['edition']
    exe = check_player(base, info)
    game = plain(base / 'game')
    check_drivers(game)
    audio = pack_path(base, info, options.sound)
    textures = pack_path(base, info, options.textures)
    saves.mkdir(exist_ok=True, parents=True)
    plain(saves)
    target = saves / 'SAVES'
    target.mkdir(exist_ok=True)
    plain(target)
    check_save_path(exe, game, saves)
    env = environment()
    args = [exe, '--game-dir', game, '--cd-dir', game, '--save-dir', saves, '--lang', ed,
            '--scale', str(options.scale)]
    if test:
        env.update(SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy', SDL_RENDER_DRIVER='software')
        script = saves.parent / 'boot.script'
        script.write_text('0.50 snap ready\n1.00 click 140 270\n2.00 snap options\n2.30 quit\n',
                          encoding='ascii')
        caps = saves.parent / 'caps'
        caps.mkdir()
        args += ['--headless', '--no-gamepad', '--script', script, '--capture-dir', caps,
                 '--max-sec', '45', '--max-movie-sec', '1']
    elif options.fullscreen:
        args.append('--fullscreen')
    with plan(game, audio, textures, options.sound == 'mixer', options.picture,
              options.movies, deep=False) as (region, media):
        require(ed == region, 'Installed executable changed.')
        env['OPENMIB_MEDIA'] = str(media)
        log.flush()
        rc = subprocess.run(args, cwd=exe.parent, env=env, stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, timeout=110 if test else None, creationflags=HIDE)
        require(rc.returncode == 0, f'Player returned {rc.returncode}. See the log for details.')
    if test:
        log.flush()
        text = Path(log.name).read_bytes().decode('utf8', 'replace')
        code = {'it': '0410', 'en': '0409'}[ed]
        require(reference_matches(text, ed, allow_previous=info['recipe'] != VERSION) and
                'Script completed after' in text and
                f'lang={ed}(0x{code})' in text and '[avi] opened ' in text and
                '[snap] ready ->' in text and 'FATAL' not in text, 'Player did not finish the boot check.')
        require(re.search(r'\[openmib-copy\] summary mode=native calls=[1-9][0-9]* '
                          r'copied=[1-9][0-9]* bytes=[1-9][0-9]* fallback=0 mismatches=0\b', text)
                and '[openmib-fields] summary mode=native' in text and 'MessageBoxA(type=0x50035)' not in text,
                'The native reader did not finish the boot check.')
        check_menu(caps, options.picture)


def check_menu(caps, picture):
    """Menu colors vary by locale. Check for an actual transition into Options."""
    width, height = (640, 480) if picture == 'off' else (1280, 960)
    header = f'P6\n{width} {height}\n255\n'.encode()
    frames = []
    for name in ('ready', 'options'):
        image = (caps / (name + '.ppm')).read_bytes()
        pixels = image[len(header):]
        require(image.startswith(header) and len(pixels) == width*height*3 and
                max(pixels) - min(pixels) >= 128, f'Unexpected or blank {name} capture.')
        frames.append(pixels[::53])
    require(sum(a != b for a, b in zip(*frames)) > len(frames[0]) // 40,
            'The player did not respond to the Options click.')


def boot_test(base, info, options, progress):
    progress('Testing movies and the main menu with temporary saves')
    with tempfile.TemporaryDirectory(dir=base, prefix='test-') as tmp:
        path = Path(tmp)
        with (path / 'boot.log').open('wb') as log:
            try:
                launch(base, info, path / 'save', options, log, test=True)
            finally:
                log.flush()
                print((path / 'boot.log').read_text(encoding='utf8', errors='replace')[-1800:], flush=True)
    progress('Movie and menu boot check passed')


def update_packs(previous, base, info, opts, progress):
    """Regenerate built-in packs. Keep verified imports without needing the artist's source folder."""
    old, record = previous
    game = base / 'game'
    for key in dict.fromkeys([*record['packs'], opts.sound, opts.textures]):
        if key in ('studio', 'pages'):
            build_pack(base, info, key, None, progress)
        elif key in ('custom', 'restored'):
            progress(f'Checking and carrying forward {key}')
            row = record['packs'][key]
            # verify_bank yields resolved paths. Normalize the parent the same way
            # before deriving relative names (notably Windows 8.3 temp paths).
            source = pack_path(old, record, key).resolve(strict=True)
            # Copy only members bound to the original files and named in the approved manifest.
            dest = base / 'packs' / row['id']
            dest.mkdir(parents=True)
            shutil.copyfile(source / 'pack.json', dest / 'pack.json')
            require(digest(dest / 'pack.json') == row['sha256'], 'Pack changed while rebuilding.')
            count = 0
            for _, _, path in verify_bank(game, info['edition'], source, PACKS[key]):
                target = dest / path.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
                count += 1
            require(count == row['count'] == sum(1 for _ in verify_bank(
                game, info['edition'], dest, PACKS[key])), 'Incomplete imported pack')
            info['packs'][key] = row
        else:
            require(key in ('original', 'mixer') and key not in record['packs'], 'Unknown pack recipe')


def install(home, sdk, opts, progress, previous=None):
    """Publish a single pointer once the private installation has passed all checks."""
    require(os.name == 'nt', 'The graphical player builder currently requires 64-bit Windows.')
    require(previous or opts.source, 'Select your original disc first.')
    source = plain(previous[0] / 'game' if previous else opts.source)
    external(home, source)
    require(shutil.disk_usage(home).free >= 4 * 1024**3, 'Allow at least 4 GiB for installation.')
    require(len(str(home)) <= 115 and len(str(sdk)) <= 120, 'Move the tools or data to a shorter path.')
    with tempfile.TemporaryDirectory(dir=home, prefix='setup-') as tmp:
        base = Path(tmp) / str(time.time_ns())
        base.mkdir()
        game = base / 'game'
        progress('Rechecking the installed originals' if previous else 'Reading the original PC disc')
        ed = disc_setup.extract(source, game, progress, opts.edition)
        progress('Checking the working copy')
        disc_setup.verify_install(game, ed, progress)
        with (base / 'build.log').open('w', encoding='utf8') as log:
            try:
                if opts.actions:
                    progress('Including the experimental native pistol action')
                build_windows.build(game, sdk, base / 'player', log, progress, actions=opts.actions)
            except Exception:
                log.flush()
                print((base / 'build.log').read_text(encoding='utf8', errors='replace')[-3000:], flush=True)
                raise
        info = {'version': 1, 'recipe': VERSION, 'edition': ed, 'player': player_files(base / 'player'),
                'packs': {}, 'launcher': updates.CURRENT, 'actions': opts.actions}
        check_player(base, info)
        progress('Indexing custom artwork slots')
        catalog = texture_catalog.catalog(game, base/'player'/PROBE)
        require(len(catalog['art']) == 1180, 'Artwork catalog incomplete.')
        (base / 'artwork.json').write_text(json.dumps(catalog, indent=2), encoding='utf8')
        if previous:
            update_packs(previous, base, info, opts, progress)
        else:
            for key in (opts.sound, opts.textures):
                require(key not in ('custom', 'restored'), 'Add your own replacements after installation.')
                if key in PACKS:
                    build_pack(base, info, key, None, progress)
        boot_test(base, info, opts, progress)
        atomic(base / 'ready.json', info)
        folder = home / ed
        folder.mkdir(exist_ok=True)
        plain(folder)
        old = snapshot(home).get(ed, {})
        old_id = read_record(folder / 'current.json')['current'] if old.get('ready') else None
        base.rename(folder / base.name)
        atomic(folder / 'current.json', {'current': base.name, 'previous': old_id})
    progress(TITLES[ed] + ' is ready')
    return ed


def operate(opts, progress):
    require(not opts.actions or opts.action in ('install', 'rebuild'),
            'Choose --actions when building the player with install or rebuild.')
    home = external(opts.home)
    with exclusive(home):
        if opts.action == 'install':
            return install(home, opts.sdk.resolve(strict=True), opts, progress)
        ed = opts.edition
        active = current(home, ed)
        require(active, 'Select an installed edition.')
        base, info = active
        if opts.action == 'rebuild':
            return install(home, opts.sdk.resolve(strict=True), opts, progress, active)
        if opts.action == 'play':
            progress('Verifying the player and selected packs')
            launch(base, info, external(home / 'saves' / ed, base), opts, sys.stdout.buffer)
        elif opts.action == 'verify':
            check(base, info, progress)
            boot_test(base, info, opts, progress)
            progress('Disc, player and packs verified')
        elif opts.action == 'pack':
            check_player(base, info)
            disc_setup.verify_install(base / 'game', ed, progress)
            build_pack(base, info, opts.pack, opts.source, progress)
            atomic(base / 'ready.json', info)
        elif opts.action == 'restore':
            record = read_record(base.parent / 'current.json')
            require(record.get('previous'), 'No previous installation')
            previous = generation(base.parent, record['previous'])
            before = read_record(previous / 'ready.json')
            require(before['edition'] == ed and before['version'] == 1, 'Wrong previous edition')
            check(previous, before, progress)
            stock = arguments().parse_args(['verify', '--edition', ed])
            boot_test(previous, before, stock, progress)
            atomic(base.parent / 'current.json', {'current': previous.name, 'previous': base.name})
            progress('Restored previous installation')
    return ed


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['install', 'verify', 'play', 'pack', 'restore', 'rebuild'])
    parser.add_argument('--source', type=Path)
    parser.add_argument('--home', type=Path, default=default_home())
    parser.add_argument('--sdk', type=Path, default=Path(sys.executable).resolve().parents[1])
    parser.add_argument('--edition', choices=TITLES)
    parser.add_argument('--sound', choices=['original', 'mixer', 'studio', 'restored'], default='original')
    parser.add_argument('--textures', choices=['original', 'pages', 'custom'], default='original')
    parser.add_argument('--picture', choices=['off', 'detail', 'shadows'], default='off')
    parser.add_argument('--pack', choices=PACKS)
    parser.add_argument('--movies', action='store_true')
    parser.add_argument('--scale', choices=[1, 2], type=int, default=2)
    parser.add_argument('--fullscreen', action='store_true')
    parser.add_argument('--actions', action='store_true',
                        help='install or rebuild with the experimental native pistol action')
    return parser


def main():
    opts = arguments().parse_args()
    def step(message):
        print('@progress ' + message, flush=True)
    ed = operate(opts, step)
    print('@ready ' + ed, flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('@error ' + str(exc).replace('\n', ' ')[:420], flush=True)
        raise
