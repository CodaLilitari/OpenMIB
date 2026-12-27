"""Local-only updater and audition fixtures. No GitHub, original assets or audio output."""
from argparse import Namespace
import copy
from io import BytesIO
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audition
import first_run
import hd_audio
import media_common as mc
import package_windows
import updates


TAG = 'v0.3.0-preview.5'


def listing(tag=TAG, preview=True, data=b'example'):
    return {'tag_name': tag, 'draft': False, 'prerelease': preview,
            'assets': [{'name': updates.ASSET, 'size': len(data), 'state': 'uploaded',
                        'browser_download_url': updates.SITE+'/download/'+tag+'/'+updates.ASSET,
                        'digest': 'sha256:' + mc.sha(data)}]}


def zip_files(pairs):
    result = BytesIO()
    with ZipFile(result,'w') as z:
        for name, data in pairs:
            z.writestr(name, data)
    return result.getvalue()


def example(tag=TAG):
    # A deliberately non-executable prefix followed by the launcher's source archive.
    return b'MZ Fixture' + zip_files([('Setup.pyw', b'x'), ('tools/updates.py', b'y'),
        ('data/setup.json', b'{}'), ('data/release.json', json.dumps({'version': tag}))])


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def test_default_off_and_interval(self):
        t = 1_800_000_000
        self.assertFalse(updates.due(self.home, t))
        self.assertFalse(list(self.home.iterdir()))
        updates.save_settings(self.home, now=t)
        self.assertFalse(updates.due(self.home, t+100000))
        updates.save_settings(self.home, True)
        self.assertFalse(updates.due(self.home, t+86399))
        self.assertTrue(updates.due(self.home, t+86400))
        self.assertTrue(updates.due(self.home, t-1))
        updates.save_settings(self.home, False)
        self.assertFalse(updates.due(self.home, t+90000))
        for bad in (b'\0', b'[]', b'{"automatic":"yes","last":0}', b'ab'*2222):
            (self.home/'updates.json').write_bytes(bad)
            self.assertFalse(updates.due(self.home, t))

    def test_release_order_and_channels(self):
        self.assertIsNone(updates.select([]))
        preview = listing('v1.0.0-preview.10')
        stable = listing('v0.9.0', False)
        rows = [stable, preview, listing('v1.0.0-preview.9')]
        self.assertEqual(updates.select(rows, 'development').tag, preview['tag_name'])
        self.assertEqual(updates.select(rows, 'v0.1.0').tag, stable['tag_name'])
        self.assertIsNone(updates.select(rows, 'v0.9.0'))
        self.assertEqual(updates.select(rows, 'v1.0.0-preview.4').tag, preview['tag_name'])
        rows.append(listing('v1.0.0', False))
        self.assertEqual(updates.select(rows, 'v1.0.0-preview.10').tag, 'v1.0.0')
        self.assertIsNone(updates.select(rows, 'v2.0.0'))

    def test_skip_drafts_and_nonmatching_tags(self):
        self.assertIsNone(updates.select([dict(listing(), draft=True),
            listing('v2.1.0', True), listing(TAG, False), listing('v../../a', False), None]))
        for tag in ['main','v1.0','v01.0.0','v1.0.0-preview.0','../../v1.0.0','v1.0.0\n',None]:
            with self.assertRaises(ValueError):
                updates.version(tag)

    def test_require_one_matching_complete_asset(self):
        for change in [{'size':True},{'size':updates.LIMIT+1},{'name':'other.zip'},
                       {'digest':None},{'digest':'sha1:abc'},{'browser_download_url':'file:///x'},
                       {'state':'new'}]:
            candidate = listing()
            candidate['assets'][0].update(change)
            with self.assertRaises(ValueError):
                updates.select([candidate])
        for multiple in [[listing(),listing()], [dict(listing(), assets=listing()['assets']*2)]]:
            with self.assertRaises(ValueError):
                updates.select(multiple)

    def test_trusted_download_origin(self):
        updates.github_address(updates.FEED)
        updates.github_address('https://release-assets.githubusercontent.com/check')
        for raw in ('file:///test', 'http://github.com/files', 'https://github.com.example.org',
                    'https://github.com@other.invalid/x','https://user@github.com/a'):
            with self.assertRaises(ValueError):
                updates.github_address(raw)

    def test_recheck_change_and_bad_payload(self):
        offered = updates.select([listing()])
        with patch.object(updates, 'fetch', return_value=json.dumps([listing(data=b'changed')])) as get:
            with self.assertRaisesRegex(ValueError, 'release changed'):
                updates.install(self.home, offered)
            self.assertEqual(get.call_count, 1)
        with patch.object(updates, 'fetch', side_effect=[json.dumps([listing()]), b'wrong!!']):
            with self.assertRaisesRegex(ValueError, 'digest'):
                updates.install(self.home, offered)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_layout_and_version(self):
        binary = example()
        members = [('OpenMIB.exe', binary), ('OpenMIB.sha256', mc.sha(binary)+'  OpenMIB.exe\n')]
        for bad in [members + [('../unexpected', b'z')], members[:1],
                    [members[0], ('OpenMIB.sha256', '0'*64+'  OpenMIB.exe')],
                    [('OpenMIB.exe', example('v2.0.0')),
                     ('OpenMIB.sha256', mc.sha(example('v2.0.0'))+'  OpenMIB.exe')]]:
            data = zip_files(bad)
            with self.assertRaises(ValueError):
                updates.unpack(data, updates.select([listing(data=data)]))

    def test_public_package_isolated_from_private_folder(self):
        stage = self.home/'staging'
        stage.mkdir()
        (stage/'kit').mkdir()
        (stage/'kit'/'unused.txt').write_text('example')
        (stage/'OpenMIB.exe').write_bytes(example())
        (stage/'OpenMIB.sha256').write_text(mc.sha(example())+'  OpenMIB.exe\n')
        offer = package_windows.release_asset(stage, TAG)
        data = (stage/updates.ASSET).read_bytes()
        with ZipFile(BytesIO(data)) as archive:
            self.assertEqual(archive.namelist(), list(updates.MEMBERS))
        def request(url, limit):
            if url == updates.FEED:
                return json.dumps([listing(data=data)]).encode()
            self.assertEqual((url,limit), (offer.url,offer.size))
            return data
        with patch.object(updates, 'fetch', side_effect=request):
            exe = updates.install(self.home,offer)
            self.assertEqual(exe, self.home.resolve()/'updates'/TAG/'OpenMIB.exe')
            self.assertEqual(exe.read_bytes(), example())
            self.assertEqual(updates.install(self.home,offer), exe)
            exe.write_bytes(b'different local file')
            with self.assertRaisesRegex(ValueError, 'different files'):
                updates.install(self.home,offer)
            self.assertEqual(exe.read_bytes(), b'different local file')
        self.assertEqual((stage/'OpenMIB.exe').read_bytes(), example())

    def test_tagged_source_version(self):
        package_windows.payload(self.home/'source.zip', TAG)
        with ZipFile(self.home/'source.zip') as archive:
            self.assertEqual(json.loads(archive.read('data/release.json')), {'version': TAG})
        with self.assertRaises(ValueError):
            package_windows.payload(self.home/'invalid.zip', 'current')


@unittest.skipUnless(sys.platform == 'win32', 'Windows launcher')
class WindowTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from launcher import App
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        number = '12345678901234567'
        folder = self.home/'en'/number
        folder.mkdir(parents=True)
        first_run.atomic(folder/'ready.json',dict(version=1,edition='en',packs={},recipe='fixture'))
        first_run.atomic(folder.parent/'current.json',dict(current=number))
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.app = App(self.root,self.home)
        self.panel = self.app.updates
        self.offer = updates.select([listing()])

    def finish(self):
        import time
        deadline = time.monotonic()+5
        while self.panel.pending and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.02)
        self.assertIsNone(self.panel.pending)

    def test_explicit_install_only_and_no_automatic_opt_in(self):
        target = self.home/'updates'/TAG/'OpenMIB.exe'
        with patch.object(updates,'latest',return_value=self.offer) as feed, \
             patch.object(updates,'install',return_value=target) as install, \
             patch('update_window.subprocess.Popen') as launch:
            self.panel.auto()
            feed.assert_not_called()
            self.panel.show()
            self.panel.install_button.invoke()
            install.assert_not_called()
            self.panel.check_button.invoke()
            self.finish()
            feed.assert_called_once_with()
            install.assert_not_called()
            launch.assert_not_called()
            self.assertFalse(updates.settings(self.home)[0])
            self.panel.install_button.invoke()
            self.finish()
            install.assert_called_once_with(self.home.resolve(),self.offer)
            self.assertEqual(launch.call_args.args[0],[target])
            self.assertFalse(updates.settings(self.home)[0])

    def test_automatic_check_offline_or_dismissed(self):
        from urllib.error import URLError
        self.panel.show()
        self.panel.enabled.set(True)
        self.panel.toggle()
        self.panel.close()
        with patch.object(updates,'latest',side_effect=URLError('offline')):
            self.panel.auto()
            self.finish()
        self.assertIsNone(self.panel.dialog)
        self.assertEqual(updates.settings(self.home),(True,0))
        with patch.object(updates,'latest',return_value=self.offer) as feed, \
             patch.object(updates,'install') as install:
            self.panel.auto()
            self.finish()
            self.assertIsNotNone(self.panel.dialog)
            self.panel.close()
            self.panel.auto()
            feed.assert_called_once_with()
            self.panel.show()
            self.panel.check_button.invoke()
            self.panel.close()
            self.finish()
            self.assertIsNone(self.panel.dialog)
            install.assert_not_called()


class ListeningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.src = self.home/'game'/'audio'/'clip.wav'
        self.src.parent.mkdir(parents=True)
        original = hd_audio.encode(1,b'\x00\x00\x01\x00'*22)
        self.src.write_bytes(original)
        self.info = {'edition':'en', 'packs':{}}
        for index,key in enumerate(['studio', 'restored']):
            stamp = str(1000000000000000+index)
            path = self.home/'packs'/stamp
            (path/'audio').mkdir(parents=True)
            candidate = hd_audio.encode(1,b'\x00\x00\x02\x00'*22) if index else original
            (path/'audio'/'clip.wav').write_bytes(candidate)
            meta = {'source':mc.sha(original), 'sha256':mc.sha(candidate), 'channels':1,
                    'processing':'master' if index else 'soxr-vhq'}
            mc.finish(path, 'en', 'audio', {'audio/clip.wav':meta})
            self.info['packs'][key] = dict(id=stamp,count=1,sha256=mc.sha((path/'pack.json').read_bytes()))

    def open_bank(self):
        with patch.object(audition,'current',return_value=(self.home,self.info)), \
             patch.object(audition,'edition',return_value='en'):
            return audition.Bank(self.home,'en')

    def test_compare_keeps_source_pcm(self):
        bank = self.open_bank()
        self.assertEqual(bank.matching('CLI','Local masters'),['audio/clip.wav'])
        self.assertFalse(bank.matching('','Stereo'))
        self.assertFalse(bank.matching('','Studio only'))
        clips = bank.clips('audio/clip.wav')
        self.assertEqual(list(clips),['Original','Studio','Local master'])
        for clip in clips.values():
            with wave.open(BytesIO(audition.playable(clip)),'rb') as audio:
                self.assertEqual(audio.readframes(clip.frames),clip.data)
                self.assertEqual(audio.getframerate(),clip.rate)
            self.assertEqual(len(list(audition.peaks(clip,194))),194)
        self.assertNotEqual(clips['Original'].data,clips['Local master'].data)
        self.assertEqual(self.src.read_bytes(),audition.playable(clips['Original']))

    def test_no_unverified_playback(self):
        bank = self.open_bank()
        with self.assertRaises(ValueError):
            bank.clips('audio/unlisted.wav')
        original = self.src.read_bytes()
        self.src.write_bytes(original[:-1])
        with self.assertRaisesRegex(ValueError,'Original recording changed'):
            bank.clips('audio/clip.wav')
        self.src.write_bytes(original)
        path = first_run.pack_path(self.home,self.info,'restored')
        (path/'audio'/'clip.wav').write_bytes(original)
        with self.assertRaisesRegex(ValueError,'bank changed'):
            bank.clips('audio/clip.wav')
        self.src.unlink()
        with self.assertRaisesRegex(ValueError,'Incomplete audio'):
            self.open_bank()

    def test_carry_only_verified_imports(self):
        new = self.home/'replacement'
        (new/'game'/'Audio').mkdir(parents=True)
        (new/'game'/'Audio'/'clip.wav').write_bytes(self.src.read_bytes())
        old = first_run.pack_path(self.home, self.info, 'restored')
        (old/'extra.bin').write_bytes(b'unrelated')
        previous = copy.deepcopy(self.info)
        state = dict(edition='en',packs={})
        opts = Namespace(sound='restored', textures='original')
        with patch.object(first_run, 'build_pack') as build:
            # Exercise the same directory under two names on every filesystem.
            alias = self.home/'packs'/'..'
            first_run.update_packs((alias,self.info),new,state,opts,print)
            build.assert_called_once_with(new,state,'studio',None,print)
        kept = first_run.pack_path(new,state,'restored')
        self.assertFalse((kept/'extra.bin').exists())
        self.assertEqual((kept/'audio'/'clip.wav').read_bytes(), (old/'audio'/'clip.wav').read_bytes())
        self.assertEqual(previous,self.info)
        self.assertFalse(self.home.joinpath('saves').exists())


if __name__ == '__main__':
    unittest.main()
