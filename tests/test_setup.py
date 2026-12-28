"""Synthetic first-run and installer tests. Never read, mount or execute a real disc."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import build_windows as win
import disc_setup as disc
import first_run as setup
import media_common as common
import package_windows as dist
import prepare_windows as kit


def number(value, n=4):
    return value.to_bytes(n, 'little') + value.to_bytes(n, 'big')


def entry(name, sector, size, folder=False):
    raw = name.encode('utf-16-be') if isinstance(name, str) else name
    n = (34+len(raw)) & ~1
    return bytes([n, 0]) + number(sector) + number(size) + bytes(7) + bytes([folder*2, 0, 0]) + \
        number(1, 2) + bytes([len(raw)]) + raw + bytes(n-33-len(raw))


def image(skip=0, filename='MiB.exe;1'):
    sectors = [bytearray(2048) for _ in range(28)]
    sectors[16][:7] = b'\x01CD001\x01'
    svd = sectors[17]
    svd[:7] = b'\x02CD001\x01'
    svd[80:88] = number(len(sectors))
    svd[88:91] = b'%/E'
    svd[128:132] = number(2048, 2)
    svd[156:190] = entry(b'\0', 19, 2048, True)
    sectors[18][:7] = b'\xffCD001\x01'
    content = (entry(b'\0', 19, 2048, True) + entry(filename, 21, 9) +
               entry('Setup.exe', 21, 5) + entry('Audio', 20, 2048, True) +
               entry('Shared DLLs', 24, 2048, True))
    sectors[19][:len(content)] = content
    sound = entry('Tone.WAV;1', 22, 2083) + entry('notes.txt', 25, 6)
    sectors[20][:len(sound)] = sound
    sectors[21][:9] = b'example01'
    sectors[22][:] = bytes(2048)
    sectors[23][:35] = b'a' * 35
    drivers = entry('RWL21.dll', 25, 1) + entry('RWDL8D21.dll', 26, 2)
    sectors[24][:len(drivers)] = drivers
    sectors[25][:1] = b'1'
    sectors[26][:2] = b'23'
    if skip:
        return b''.join(b'd'*skip + block + b'e'*(304-skip) for block in sectors)
    return b''.join(sectors)


def quiet(_):
    pass


class SourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.iso = self.root / 'First disc.iso'
        self.iso.write_bytes(image())
        self.target = self.root / 'player'
        self.files = {'mib.exe': b'example01', 'rwl21.dll': b'1', 'rwdl8d21.dll': b'23',
                      'audio/tone.wav': bytes(2048) + b'a'*35}
        groups = {}
        for name in ('base', 'audio'):
            subset = {k: v for k, v in self.files.items() if disc.group(k) == name}
            groups[name] = {'count': len(subset), 'size': sum(map(len, subset.values())),
                            'sha256': disc.group_hash({k: common.sha(v) for k, v in subset.items()})}
        for obj, value in [(disc.EDITIONS, {'en': {'files': {'mib.exe': common.sha(b'example01')}}}),
                           (disc.RECIPES, {'en': {'title': 'Test', 'drivers': 'Shared DLLs', 'groups': groups}})]:
            change = patch.dict(obj, value, clear=True)
            change.start()
            self.addCleanup(change.stop)

    def test_joliet_and_two_raw_sector_layouts(self):
        for n in (0, 16, 24):
            with self.subTest(skip=n):
                data = image(n)
                table = disc.Joliet(BytesIO(data)).collect()
                ed, files = disc.identify(table)
                self.assertEqual(ed, 'en')
                self.assertEqual({k: row.read() for k,row in files.items()}, self.files)

    def test_extraction_is_filtered_and_reversible(self):
        self.assertEqual(disc.extract(self.iso, self.target, quiet), 'en')
        self.assertEqual({f.relative_to(self.target).as_posix().lower(): f.read_bytes()
                          for f in self.target.rglob('*') if f.is_file()}, self.files)
        self.assertEqual(self.iso.read_bytes(), image())
        disc.verify_install(self.target, 'en', quiet)
        self.assertEqual(disc.extract(self.target, self.root / 'copy', quiet), 'en')
        with self.assertRaises(ValueError):
            disc.extract(self.iso, self.target, quiet)

    def test_changed_track_same_length_never_committed(self):
        other = bytearray(image())
        other[22*2048+3] = 13
        self.iso.write_bytes(other)
        with self.assertRaisesRegex(ValueError, 'audio files do not match'):
            disc.extract(self.iso, self.target, quiet)
        self.assertEqual(list(self.root.iterdir()), [self.iso])

    def test_wrong_edition_or_missing_driver(self):
        with self.assertRaisesRegex(ValueError, 'changed edition'):
            disc.extract(self.iso, self.target, quiet, 'it')
        table = disc.Joliet(BytesIO(image())).collect()
        del table['shared dlls/rwl21.dll']
        with self.assertRaisesRegex(ValueError, 'Missing rwl21.dll'):
            disc.identify(table)
        self.assertFalse(self.target.exists())

    def test_reject_bad_extent_directory_and_geometry(self):
        for i, v in [(17*2048+84, 9), (17*2048+128, 1), (19*2048, 33),
                     (19*2048+34+25, 128), (19*2048+34+2, 90)]:
            data = bytearray(image())
            data[i] = v
            with self.subTest(byte=i), self.assertRaises(ValueError):
                disc.Joliet(BytesIO(data)).collect()
        with self.assertRaises(ValueError):
            disc.Joliet(BytesIO(image()[:-128]))

    def test_directory_loop(self):
        data = bytearray(image())
        loop = entry('Audio', 19, 2048, True)
        data[19*2048:19*2048+len(loop)] = loop
        with self.assertRaisesRegex(ValueError, 'tree'):
            disc.Joliet(BytesIO(data)).collect()

    def test_reject_disc_path_collisions(self):
        with self.assertRaises(ValueError):
            disc.Joliet(BytesIO(image(filename='../MiB.exe'))).collect()
        table = {}
        item = disc.File(1, lambda: b'1')
        disc.record(table, 'Art/a.bmp', item)
        for name in ('art/A.bmp', 'Art/../a.bmp', 'audio/aux.wav', 'audio/test:bad.wav', 'art/con.bmp'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                disc.record(table, name, item)

    def test_cue(self):
        cue = self.root / 'disc.cue'
        template = 'REM Synthetic\nFILE "{}" BINARY\n  TRACK 01 MODE1/2352\n    INDEX 01 00:00:00\n'
        raw = self.root / 'bin with spaces.bin'
        raw.write_bytes(image(16))
        cue.write_text(template.format(raw.name))
        self.assertEqual(disc.extract(cue, self.target, quiet), 'en')
        for name in ('../outside.bin', 'C:\\other.bin', 'run.exe'):
            cue.write_text(template.format(name))
            with self.assertRaises(ValueError):
                disc.cue_image(cue)

    def test_zip_uses_only_one_member_as_data(self):
        archive = self.root / 'archive.zip'
        with ZipFile(archive, 'w') as z:
            z.writestr('folder/track.iso', image())
            z.writestr('unused/setup.exe', b'ignore')
        self.assertEqual(disc.extract(archive, self.target, quiet), 'en')
        self.assertFalse((self.root / 'folder').exists())
        with ZipFile(archive, 'a') as z:
            z.writestr('second.img', image(24))
        with self.assertRaisesRegex(ValueError, 'one ISO'):
            disc.inspect(archive)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_exclusive_session_lock(self):
        with setup.exclusive(self.root):
            with self.assertRaisesRegex(ValueError, 'running game'):
                with setup.exclusive(self.root):
                    self.fail('Two writers')
        with setup.exclusive(self.root):
            pass

    def test_install_records_fail_closed(self):
        key = '1234567890123456789'
        folder = self.root / 'en' / key
        folder.mkdir(parents=True)
        self.assertIsNone(setup.current(self.root, 'en'))
        setup.atomic(folder.parent/'current.json', {'current': '../other'})
        self.assertFalse(setup.snapshot(self.root)['en']['ready'])
        setup.atomic(folder.parent/'current.json', {'current': key})
        info = {'edition': 'en', 'version': 1, 'packs': {}, 'recipe': kit.VERSION}
        setup.atomic(folder/'ready.json', info)
        self.assertEqual(setup.current(self.root, 'en'), (folder, info))
        self.assertTrue(setup.snapshot(self.root)['en']['recipe'])
        setup.atomic(folder/'ready.json', dict(info, edition='it'))
        self.assertFalse(setup.snapshot(self.root)['en']['ready'])
        self.assertFalse((self.root / 'saves').exists())

    def test_pack_identity_and_manifest(self):
        key = '1234567890123456789'
        path = self.root/'packs'/key
        path.mkdir(parents=True)
        marker = path/'pack.json'
        marker.write_bytes(b'{}')
        info = {'packs': {'pages': {'id': key, 'sha256': kit.digest(marker)}}}
        self.assertEqual(setup.pack_path(self.root, info, 'pages'), path)
        self.assertIsNone(setup.pack_path(self.root, info, 'original'))
        with self.assertRaises(ValueError):
            setup.pack_path(self.root, info, 'studio')
        marker.write_bytes(b'[]')
        with self.assertRaisesRegex(ValueError, 'manifest'):
            setup.pack_path(self.root, info, 'pages')

    def test_low_color_menu_must_actually_respond(self):
        a, b = self.root/'ready.ppm', self.root/'options.ppm'
        header = b'P6\n640 480\n255\n'
        part = bytes(640*240*3)
        bright = b'\xff' * len(part)
        a.write_bytes(header + part + bright)
        b.write_bytes(header + bright + part)
        setup.check_menu(self.root, 'off')
        b.write_bytes(a.read_bytes())
        with self.assertRaisesRegex(ValueError, 'Options'):
            setup.check_menu(self.root, 'off')
        b.write_bytes(header + part*2)
        with self.assertRaisesRegex(ValueError, 'blank'):
            setup.check_menu(self.root, 'off')
        with self.assertRaisesRegex(ValueError, 'capture'):
            setup.check_menu(self.root, 'detail')

    def test_player_must_target_isolated_save_root(self):
        saves = self.root / 'test' / 'saves'
        game = self.root / 'game'
        (saves / 'SAVES').mkdir(parents=True)
        game.mkdir()
        for parent in (saves, game):
            result = str(parent / 'SAVES' / 'Save0000.MiB').encode('utf8') + b'\n'
            with patch.object(setup.subprocess, 'check_output', return_value=result):
                if parent == saves:
                    setup.check_save_path(self.root / 'test.exe', game, saves)
                else:
                    with self.assertRaisesRegex(ValueError, 'isolate'):
                        setup.check_save_path(self.root / 'test.exe', game, saves)
        self.assertFalse(list(game.iterdir()))

    def test_cache_is_verified_offline(self):
        path = self.root / 'archive.zip'
        info = {'file': path.name, 'size': 4, 'sha256': common.sha(b'ABCD')}
        with patch.object(kit.urllib.request, 'urlopen', side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, 'Missing'):
                kit.download(info, self.root, False)
            path.write_bytes(b'ABDC')
            with self.assertRaisesRegex(ValueError, 'Wrong cached'):
                kit.download(info, self.root, False)
            path.write_bytes(b'ABCD')
            self.assertEqual(kit.download(info, self.root, False), path)

    def test_reference_upgrades_preserve_previous_downloads(self):
        for key, repo, previous in (('reference', 'mib-recomp', 'reference.zip'),
                                    ('pcrecomp', 'pcrecomp', 'pcrecomp.zip')):
            with self.subTest(key=key):
                package = kit.PACKAGES[key]
                commit = package['url'].rsplit('/', 1)[-1]
                self.assertRegex(commit, r'^[0-9a-f]{40}$')
                self.assertEqual(package['file'], f'{repo}-{commit}.zip')
                self.assertEqual(package['url'], f'https://codeload.github.com/CodaLilitari/{repo}/zip/{commit}')
                old = self.root / previous
                old.write_bytes(b'previous release')
                info = dict(package, size=4, sha256=common.sha(b'ABCD'))
                with self.assertRaisesRegex(ValueError, 'Missing'):
                    kit.download(info, self.root, False)
                new = self.root / package['file']
                new.write_bytes(b'ABCD')
                self.assertEqual(kit.download(info, self.root, False), new)
                self.assertEqual(old.read_bytes(), b'previous release')

    def test_windows_host_sources_are_pinned(self):
        from link_media import PINS, pinned_source

        for name in ('hle_path.c', 'ddraw.c'):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    pinned_source(name, b'not the pinned source')
                with patch.dict(PINS, {name: common.sha(b'original\n')}):
                    self.assertEqual(pinned_source(name, b'original\r\n'), 'original\n')
        self.assertEqual(sorted(win.INVENTORY), sorted(disc.RECIPES))
        self.assertEqual(set(win.INVENTORY['it']), {'Item', 'Weapon', 'Sprite2D'})

    def test_native_action_requires_a_build(self):
        parser = setup.arguments()
        for stage in ('install', 'rebuild'):
            self.assertFalse(parser.parse_args([stage]).actions)
            self.assertTrue(parser.parse_args([stage, '--actions']).actions)
        for stage in ('play', 'pack', 'restore', 'verify'):
            opts = parser.parse_args([stage, '--actions', '--home', str(self.root)])
            with self.assertRaisesRegex(ValueError, 'when building'):
                setup.operate(opts, self.fail)
        self.assertEqual(set(win.ACTIONS), {'en', 'it'})
        for hooks in win.ACTIONS.values():
            self.assertEqual(len(set(hooks)), 4)
            self.assertIn('00425870', hooks)

    def test_only_tool_sources_are_packaged(self):
        output = self.root / 'source.zip'
        dist.payload(output)
        with ZipFile(output) as archive:
            files = archive.namelist()
            self.assertEqual(len(set(files)), len(files))
            for path in files:
                self.assertIn(Path(path).suffix, {'.c', '.h', '.py', '.pyw', '.json'})
                self.assertNotIn('..', Path(path).parts)
            self.assertEqual({f for f in files if f.endswith('.json')},
                             {'data/editions.json','data/setup.json','data/release.json'})
            self.assertIn('Setup.pyw', files)
            self.assertIn('tools/weapon_bridge.c', files)
            self.assertIn('tools/weapon_guest.h', files)
            self.assertTrue(all(x['url'].startswith('https://') and len(x['sha256']) == 64
                                and x['size'] > 0 for x in kit.PACKAGES.values()))
        self.assertIsNone(kit.selected('reference', 'docs/capture.png'))
        self.assertIsNone(kit.selected('reference', 'src/recomp/gen/part.c'))
        self.assertIsNone(kit.selected('pcrecomp', 'games/private.exe'))

    def test_extraction_outside_checkout(self):
        (self.root / '.git').mkdir()
        with self.assertRaisesRegex(ValueError, 'outside Git'):
            common.external(self.root/'private')
        with self.assertRaises(ValueError):
            common.external(common.ROOT/'private')

    def test_failed_pack_does_not_publish(self):
        info = {'edition': 'it', 'packs': {'studio': {'id': '1234567890123456'}}}
        before = json.dumps(info)
        with patch.object(setup.hd_audio, 'build', side_effect=ValueError('bad audio')):
            with self.assertRaisesRegex(ValueError, 'bad audio'):
                setup.build_pack(self.root, info, 'studio', None, quiet)
        self.assertEqual(json.dumps(info), before)
        self.assertEqual(list((self.root/'packs').iterdir()), [])

    def test_edition_records_and_package_metadata(self):
        self.assertEqual(set(disc.RECIPES), {'en', 'it'})
        for ed, count in [('en', 903), ('it', 896)]:
            groups = disc.RECIPES[ed]['groups']
            self.assertEqual(set(groups), {'base','audio','art','movies','data'})
            self.assertEqual(groups['audio']['count'], count)
            self.assertEqual(groups['movies']['count'], 44)
            self.assertTrue(all(len(row['sha256']) == 64 for row in groups.values()))


if __name__ == '__main__':
    unittest.main()
