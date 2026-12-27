"""Build an edition-specific Windows player in a private, fresh staging folder."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from link_media import PINS, adjust, patch
from media_common import EDITIONS, ROOT, edition, external, require, sha
from prepare_windows import environment, ready


def run(argv, work, env, seconds, log):
    proc = subprocess.run(argv, cwd=work, env=env, timeout=seconds,
                          stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if proc.returncode:
        raise ValueError(f'{Path(argv[0]).name} returned {proc.returncode}. See the setup log.')


def build_env(sdk, work):
    env = environment()
    system = Path(os.environ['SystemRoot'])
    env.update(PCRECOMP=str(sdk / 'pcrecomp'), TMP=str(work), TEMP=str(work),
               PATH=os.pathsep.join(map(str, [sdk/'w64devkit/bin', system/'System32', system])))
    return env


def lift(game, sdk, work, env, log, progress):
    """Invoke the pinned pipeline only after the complete disc check."""
    ref = work / 'reference'
    shutil.copytree(sdk / 'reference', ref)
    for script, message in (('tools/catalog.py', 'Reading the executable and both graphics libraries'),
                            ('run_lift.py', 'Translating the original Windows code locally')):
        progress(message)
        run([sdk / 'python/python.exe', '-s', '-B', '-u', ref / script, '--game-dir', game],
            ref, env, 900, log)
    return ref


def windows_paths(payload):
    """Allow the overlay to normalize the tail after a Windows host drive prefix."""
    require(sha(payload) == '74d6e04498fd94b5d68186517ec4e7621cb278c1d7b27ef5d1deb24338295de7',
            'Unexpected host path source')
    start = 'static int normalize_absolute(const char *path, char *out, size_t n) {'
    return adjust(payload.decode('utf8'), [(start, start + """
    /* realpath() on Windows returns C:/... . Keep the drive in the comparison
       and apply the original root/parent rules only to the portion after it. */
    if (path && path[0] && path[1] == ':' && path[2] == '/' && n > 2) {
        out[0] = path[0];
        out[1] = ':';
        out += 2;
        path += 2;
        n -= 2;
    }""")])


# Keep the three live record boundaries in sync with link_reference.sh.
INVENTORY = {
    'it': {'Item': '0043A1D0', 'Weapon': '0042FB60', 'Sprite2D': '0043FB60'},
    'en': {'Item': '0043A1E0', 'Weapon': '0042FB70', 'Sprite2D': '0043FA80'},
}


# Opt-in only. Match the caller and nested effects in the Linux actions link.
ACTIONS = {
    'it': ('0042F920', '00443A62', '00423C80', '00425870'),
    'en': ('0042F930', '00443982', '00423C60', '00425870'),
}


def sources(sdk, ref, obj, region, *, actions=False):
    summary = json.loads((ref / 'work/lift_summary.json').read_bytes())
    gen = ref / 'src/recomp/gen'
    pins = EDITIONS[region]['files']
    header = (gen / 'mib_build.h').read_text(encoding='utf8')
    require(summary['build'] == f'retail-{region}-1.00' and
            summary['exe_sha256'] == pins['mib.exe'] and
            summary['modules'] == ['mib', 'rwl21', 'rwdl8d21'] and
            summary['dispatch_entries'] == {'it': 8948, 'en': 8941}[region] and
            summary['lift_errors'] == 0 and all(pins[k] in header for k in
                                               ('mib.exe', 'rwl21.dll', 'rwdl8d21.dll')),
            'Unexpected local translation. Check the edition and toolkit.')
    runtime = ref / 'src/runtime'
    pcr = sdk / 'pcrecomp/runtime'
    hle = pcr / 'win32hle'
    headers = (ROOT / 'include', ROOT / 'tools', runtime, gen, hle / 'win', pcr / 'recomp32',
               hle, pcr, sdk / 'sdl/include', sdk / 'sdl/include/SDL2', sdk / 'fonts/include',
               sdk / 'fonts/include/SDL2', sdk / 'ffmpeg/include', sdk / 'zlib')
    common = ['-std=gnu11', '-DRECOMP_MEM_BASE=0x100000000000ull', '-DRECOMP_LOCAL_REGS',
              '-DRECOMP_RETADDR=0u', '-DMIB_WITH_FFMPEG', '-DSDL_MAIN_HANDLED',
              f'-DOM_REGION="{region}"', '-D_FILE_OFFSET_BITS=64', '-fwrapv',
              *('-I' + str(path) for path in headers)]
    system = [*common, '-O2', '-include', 'posix.h', '-Wall', '-Wno-unused-function',
              '-Wno-unused-but-set-variable']
    hosts = [s for s in sorted(hle.glob('*.c')) if not s.name.endswith('_selftest.c') and
             s.name not in ('host.c', 'd3d_vulkan.c')]
    hosts += sorted((hle / 'win').glob('*.c')) + [runtime / 'mib_host.c', runtime / 'mib_avi.c']
    for src in hosts:
        flags = system
        if src.name == 'hle_path.c':
            code = windows_paths(src.read_bytes().replace(b'\r\n', b'\n'))
            src = obj / src.name
            src.write_text(code, encoding='utf8', newline='\n')
        elif src.name in PINS:
            payload = src.read_bytes().replace(b'\r\n', b'\n')
            require(sha(payload) == PINS[src.name], f'Unexpected host source {src.name}')
            code = patch(src.name, payload.decode())
            if src.name == 'mib_host.c':
                flags = [*system, '-Dmain=om_reference_main']
                # The pinned host uses strcasestr only as a boolean.
                code = adjust(code, [('    signal(SIGBUS,  crash_handler);', ''),
                                     ('#include <strings.h>', """#include <strings.h>
static int om_contains(const char *text, const char *key) {
    size_t n = strlen(key);
    for (; *text; ++text) if (!strncasecmp(text, key, n)) return 1;
    return !n;
}""")]).replace('strcasestr(', 'om_contains(')
            src = obj / src.name
            src.write_text(code, encoding='utf8', newline='\n')
        yield src, flags
    for src in (ROOT/'src/media.c', ROOT/'src/movie.c', ROOT/'tools/media_host.c'):
        flags = [*common, '-O2', '-Wall', '-Wextra', '-Werror']
        if src.name == 'media_host.c':
            flags += ['-D__real_main=om_reference_main', '-D__wrap_main=main']
        yield src, flags
    for name in ('adler32', 'crc32', 'inffast', 'inflate', 'inftrees', 'uncompr', 'zutil'):
        yield sdk / 'zlib' / (name + '.c'), ['-O2', '-std=gnu11']
    generated = [s for s in sorted(gen.rglob('recomp_*.c')) if s.name != 'recomp_part.c']
    require(len(generated) == summary['compiled_units'], 'Unexpected generated unit count')
    for src in generated:
        yield src, [*common, '-O1', '-w']

    # Same two bounded substitutions as the Linux --inventory player. No replay
    # timer or audio scheduler, diagnostic script, or scene observation hooks.
    adapters = ['-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
                '-DOM_' + region.upper(), '-DOM_PLAY_READS', '-DOM_FILES', '-DOM_NATIVE',
                '-DOM_INVENTORY', '-I' + str(ROOT / 'include'), '-isystem', pcr / 'recomp32',
                *('-DOM_' + k + '=sub_' + v for k, v in INVENTORY[region].items())]
    if actions:
        adapters.append('-DOM_ACTIONS')
        yield ROOT / 'tools/weapon_bridge.c', adapters
    for name in ('tools/trace.c', 'tools/buffer_bridge.c', 'tools/inventory_bridge.c',
                 'src/stream.c', 'src/inventory.c'):
        yield ROOT / name, adapters


def windows_manifest(sdk, obj, env, log):
    """Make CRT paths and the UTF-8 media plan agree on modern Windows."""
    (obj / 'openmib.manifest').write_text("""<?xml version="1.0" encoding="UTF-8"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity name="OpenMIB.Player" type="win32" version="1.0.0.0" processorArchitecture="amd64"/>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <activeCodePage xmlns="http://schemas.microsoft.com/SMI/2019/WindowsSettings">UTF-8</activeCodePage>
    </windowsSettings>
  </application>
</assembly>
""", encoding='ascii')
    (obj / 'openmib.rc').write_text('1 24 "openmib.manifest"\n', encoding='ascii')
    run([sdk / 'w64devkit/bin/windres.exe', 'openmib.rc', '-O', 'coff', '-o', 'openmib.res.o'],
        obj, env, 60, log)


def compile_player(sdk, ref, obj, player, region, env, log, progress, jobs=2, *, actions=False):
    compiler = sdk / 'w64devkit/bin/gcc.exe'
    obj.mkdir()
    player.mkdir()
    inputs = list(sources(sdk, ref, obj, region, actions=actions))

    def compile_one(pair):
        i, (src, flags) = pair
        path = obj / f'{i:03}.o'
        print('Compiling', src.name, file=log, flush=True)
        run([compiler, *flags, '-c', src, '-o', path], obj, env, 300, log)
        return path.name

    objects = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        # Submit in small groups so cancel or a compiler error does not
        # leave the remaining build running.
        for i in range(0, len(inputs), jobs):
            progress(f'Building the player ({i}/{len(inputs)})')
            objects.extend(pool.map(compile_one, enumerate(inputs[i:i+jobs], i)))
    progress('Linking the Windows player')
    libs = [sdk / name / 'lib' for name in ('sdl', 'fonts', 'ffmpeg')]
    hooks = ('hle_host_path', 'hle_gdi_surface_dc', 'hle_gdi_release_dc', 'hle_gdi_make_dib',
             'hle_dd_frame', 'sub_004031A0', 'sub_00411BA0', 'read', '_exit',
             *('sub_' + addr for addr in INVENTORY[region].values()))
    if actions:
        hooks += tuple('sub_' + addr for addr in ACTIONS[region])
    exe = player / 'OpenMIB-Player.exe'
    windows_manifest(sdk, obj, env, log)
    run([compiler, *objects, 'openmib.res.o', *('-L' + str(x) for x in libs),
         *('-Wl,--wrap=' + h for h in hooks), '-Wl,--stack,16777216', '-static-libgcc', '-s',
         '-lSDL2_ttf', '-lSDL2', '-lavformat', '-lavcodec', '-lavutil', '-lswscale',
         '-lswresample', '-lws2_32', '-lwinpthread', '-lm', '-o', exe], obj, env, 300, log)
    for name in ('sdl', 'fonts', 'ffmpeg'):
        for dll in (sdk / name / 'bin').glob('*.dll'):
            if not dll.name.startswith(('avdevice-', 'avfilter-')):
                shutil.copy2(dll, player / dll.name)
    compile_probe(sdk, obj, player, env, log)
    return exe


def compile_probe(sdk, obj, player, env, log):
    names = 'index bitmap stream shot layout scene script prefix inventory file media movie probe'
    run([sdk / 'w64devkit/bin/gcc.exe', '-O2', '-std=c11', '-s', 'openmib.res.o', '-I' + str(ROOT / 'include'),
         *(ROOT / 'src' / (x + '.c') for x in names.split()), '-o', player / 'openmib-probe.exe'],
        obj, env, 180, log)


def build(game, sdk, player, log, progress=print, *, actions=False):
    require(ready(sdk), 'First prepare the Windows tools.')
    region = edition(game)
    player = external(player, game, sdk)
    require(not player.exists(), 'Use a new player directory.')
    with tempfile.TemporaryDirectory(dir=player.parent, prefix='compile-') as tmp:
        work = Path(tmp)
        env = build_env(sdk, work)
        ref = lift(game, sdk, work, env, log, progress)
        path = compile_player(sdk, ref, work / 'obj', player, region, env, log, progress,
                              actions=actions)
        return path
