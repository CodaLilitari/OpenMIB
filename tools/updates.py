"""Opt-in update checks and side-by-side installation of official Windows launchers."""
from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from zipfile import ZipFile

from media_common import ROOT, external, plain, require, sha

REPO = 'CodaLilitari/OpenMIB'
SITE = 'https://github.com/' + REPO + '/releases'
FEED = 'https://api.github.com/repos/' + REPO + '/releases?per_page=100'
ASSET = 'OpenMIB-Windows-x64.zip'
MEMBERS = ('OpenMIB.exe', 'OpenMIB.sha256')
LIMIT = 16 * 1024 * 1024
TAG = re.compile(r'v(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})'
                 r'(?:-preview\.([1-9][0-9]{0,4}))?')
DEVELOPMENT = 'development'
CURRENT = json.loads((ROOT / 'data/release.json').read_bytes())['version']


def version(tag):
    if tag == DEVELOPMENT:
        return (-1, 0, 0, False, 0)
    match = TAG.fullmatch(tag) if isinstance(tag, str) else None
    require(match, 'Expected vX.Y.Z or vX.Y.Z-preview.N')
    major, minor, patch, preview = match.groups()
    return int(major), int(minor), int(patch), preview is None, int(preview or 0)


def settings(home):
    try:
        path = plain(home / 'updates.json')
        require(path.stat().st_size < 4096, 'Invalid update settings')
        row = json.loads(path.read_bytes())
        if isinstance(row, dict) and type(row.get('last')) is int and type(row.get('automatic')) is bool:
            return row['automatic'], row['last']
    except (ValueError, OSError):
        pass
    return False, 0


def save_settings(home, enabled=None, now=None):
    from first_run import atomic
    auto, last = settings(home)
    if enabled is not None:
        auto = bool(enabled)
    if now is not None:
        last = int(now)
    home.mkdir(exist_ok=True, parents=True)
    atomic(home / 'updates.json', {'automatic': auto, 'last': last})


def due(home, now):
    auto, last = settings(home)
    return auto and (last <= 0 or last > now or now - last >= 24*3600)


@dataclass(frozen=True)
class Offer:
    tag: str
    size: int
    digest: str

    @property
    def url(self):
        return f'{SITE}/download/{self.tag}/{ASSET}'


def select(rows, current=CURRENT):
    """The highest compatible published tag wins. Never silently step down on a bad asset."""
    require(isinstance(rows, list) and len(rows) <= 100, 'Unexpected GitHub release list')
    local = version(current)
    candidates = []
    for release in rows:
        if not isinstance(release, dict) or release.get('draft') is not False:
            continue
        key = release.get('tag_name')
        if not isinstance(key, str) or not TAG.fullmatch(key):
            continue
        value = version(key)
        if release.get('prerelease') is not (not value[3]):
            continue
        if value > local and (not local[3] or value[3]):
            candidates.append((value, release))
    if not candidates:
        return None
    high = max(key for key, _ in candidates)
    best = [release for key, release in candidates if key == high]
    require(len(best) == 1, 'Ambiguous release version')
    release, = best
    assets = release.get('assets')
    require(isinstance(assets, list), 'Missing release assets')
    choices = [a for a in assets if isinstance(a, dict) and a.get('name') == ASSET]
    require(len(choices) == 1, 'The latest release needs one Windows launcher ZIP.')
    asset, = choices
    size, digest = asset.get('size'), asset.get('digest')
    require(asset.get('state') == 'uploaded' and type(size) is int and 0 < size <= LIMIT,
            'Incomplete or oversized Windows release')
    require(isinstance(digest, str) and re.fullmatch('sha256:[0-9a-f]{64}', digest),
            'A GitHub SHA-256 digest is required.')
    offer = Offer(release['tag_name'], size, digest[7:])
    require(asset.get('browser_download_url') == offer.url, 'Unexpected release address')
    return offer


def github_address(url):
    parsed = urlsplit(url)
    require(parsed.scheme == 'https' and parsed.netloc in {
        'api.github.com', 'github.com', 'release-assets.githubusercontent.com',
        'objects.githubusercontent.com'}, 'Unexpected GitHub download host')


class Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        github_address(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit):
    github_address(url)
    request = Request(url, headers={'User-Agent': 'OpenMIB-Windows-Updates',
                                    'Accept': 'application/vnd.github+json' if url == FEED
                                    else 'application/octet-stream'})
    deadline = time.monotonic() + (20 if url == FEED else 90)
    with build_opener(Redirects).open(request, timeout=12) as response:
        github_address(response.url)
        require(response.status == 200, 'GitHub did not return a complete response.')
        buf = bytearray()
        while block := response.read(65536):
            require(time.monotonic() <= deadline and len(buf) + len(block) <= limit,
                    'Update exceeded its time or size limit.')
            buf.extend(block)
        return bytes(buf)


def latest(current=CURRENT):
    return select(json.loads(fetch(FEED, 6 * 1024 * 1024)), current)


def validate_launcher(raw, tag):
    """Inspect the .NET embedded ZIP as data without starting the program."""
    require(raw[:2] == b'MZ' and 0 < len(raw) <= LIMIT, 'Unexpected Windows launcher')
    with ZipFile(BytesIO(raw)) as z:
        names = z.namelist()
        require(1 <= len(names) == len(set(names)) <= 200 and
                {'Setup.pyw', 'tools/updates.py', 'data/release.json', 'data/setup.json'} <= set(names),
                'Missing or duplicate launcher sources')
        for member in z.infolist():
            name = member.filename
            require(re.fullmatch(r'(?:(?:data|tools|include|src)/)?[a-zA-Z0-9_]+\.(?:pyw?|json|[ch])', name)
                    and 0 < member.file_size <= 256000, 'Unexpected launcher source')
        require(sum(m.file_size for m in z.infolist()) <= LIMIT and z.testzip() is None,
                'Launcher source payload is incomplete')
        require(json.loads(z.read('data/release.json')) == {'version': tag},
                'Launcher version does not match the release.')


def unpack(data, offer):
    require(len(data) == offer.size and sha(data) == offer.digest, 'ZIP digest or length mismatch')
    with ZipFile(BytesIO(data)) as archive:
        require(sorted(archive.namelist()) == sorted(MEMBERS), 'Unexpected Windows ZIP layout')
        for info in archive.infolist():
            require(not info.flag_bits & 1 and not stat.S_ISLNK(info.external_attr >> 16) and
                    0 < info.file_size <= (LIMIT if info.filename == MEMBERS[0] else 128),
                    'Unexpected Windows ZIP file')
        exe, checksum = (archive.read(key) for key in MEMBERS)
    require(checksum.split() == [sha(exe).encode('ascii'), b'OpenMIB.exe'], 'Launcher digest mismatch')
    validate_launcher(exe, offer.tag)
    return exe, checksum


def install(home, approved, current=CURRENT):
    """Install only the same offer the user accepted, in its own version directory."""
    require(isinstance(approved, Offer) and version(approved.tag) > version(current),
            'Expected a newer Windows release.')
    require(latest(current) == approved, 'The release changed. Check again before downloading.')
    raw = fetch(approved.url, approved.size)
    exe, checksum = unpack(raw, approved)
    home = external(home)
    parent = home / 'updates'
    parent.mkdir(parents=True, exist_ok=True)
    plain(parent)
    dest = parent / approved.tag
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=parent, prefix='download-') as tmp:
            staging = Path(tmp) / 'checked'
            staging.mkdir()
            (staging / MEMBERS[0]).write_bytes(exe)
            (staging / MEMBERS[1]).write_bytes(checksum)
            staging.rename(dest)
    require(sorted(x.name for x in plain(dest).iterdir()) == sorted(MEMBERS),
            'The update directory contains other files. Choose a clean destination.')
    for name, expected in zip(MEMBERS, (exe, checksum)):
        path = plain(dest / name)
        require(path.stat().st_size == len(expected) and path.read_bytes() == expected,
                'The existing update has different files. The old version was kept.')
    return dest / MEMBERS[0]
