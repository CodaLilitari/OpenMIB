"""Optional offline speech and effects recipe. Produces hash-keyed WAV masters only."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch
import zipfile

import disc_setup as disc
import hd_audio as hd
from media_common import external, plain, require, sha
from prepare_windows import digest

# Only the three local FlashSR checkpoints tested with the original inference package.
# Neither this tool nor the launcher fetches model code or checkpoints.
CHECKPOINTS = {
    'student_ldm.pth': 'f5c373b8748327d69b923c3f2de802a2f5b07f3ede01a1c528a4e5f92ce34ff3',
    'sr_vocoder.pth': '3c3f030afc1cbf5d6c555cb5b895fdf61806e1237da19318f3d6a846943c0af3',
    'vae.pth': '7dbbea1f52832625a899344bfa91d48e7fd9499db95cf0b8e6d1ee065c3f4e09',
}
SPEECH = re.compile(
    r'(?:shvv|hqvv|hq[jkl]|cvv|bum|nyvv|nypv|doctor|arcdoc|crazy|guard|zed|miner|prst|'
    r'taunt|waiter|patient|rought?)[0-9]+[ab]?|nycrazy|toughguy|nicesuit|whatlook|whatdo|letsget|caught')
EFFECT = re.compile(
    r'click|lightup|neural2?|bug(?:step|atck|hurt|die|brth|strng|eathd|patrl)[0-9]?|clank5|'
    r'chain[12]|stonemov|steeldr|skip(?:step|hit|boom|atk|hnd|str)[0-9]?|newt(?:hit|die)|'
    r'frog(?:hurt|pnch)|humpain[0-9]|mine[0-9]die|frgpnch2|hydro[0-9]|tubclink|invisgun|'
    r'braingun|evator|cricket|elcupa1?|ampuzopn|accessd')


def kind(key, wave):
    """Allow only identified mono dialogue and effects. Everything else stays on VHQ."""
    if (wave.channels != 1 or wave.rate not in (11025, 22050) or wave.sampler or
            wave.frames < .075 * wave.rate):
        return None
    stem = key.rsplit('/', 1)[-1][:-4]
    if key.startswith(('audio/agentj/', 'audio/agentk/', 'audio/agentl/')) or SPEECH.fullmatch(stem):
        return 'speech'
    if EFFECT.fullmatch(stem):
        return 'sfx'
    return None


# Two filenames also appear as byte-identical duplicates of classified recordings.
ALIASES = {
    '924ed5bdacf4adb2920ef31b2f29c13acc63c329975bf80218831b8181194b90': 'sfx',
    'e34c411ea4bec58fecd6dd10f23b33b49a287fbf692e376b12731ecf5136974e': 'speech',
}


def jobs(files):
    selected = {}
    counts = Counter()
    for path, entry in sorted(files.items()):
        if not path.startswith('audio/'):
            continue
        data = entry.read()
        key = sha(data)
        category = kind(path, hd.parse(data, retail=True)) or ALIASES.get(key)
        counts[category or 'studio'] += 1
        if category:
            selected.setdefault(key, (entry, category))
    return selected, counts


def quality(x, y, rate, gain, whole_gain):
    """Reject an alignment, level, peak or high-band outlier before offering a master."""
    import numpy as np
    from scipy import signal
    require(len(x) == len(y) and np.isfinite(y).all(), 'invalid restoration samples')
    low = signal.butter(6, rate*.31, fs=hd.RATE, output='sos')
    a, b = (signal.sosfilt(low, channel) for channel in (x, y))
    corr = np.dot(a, b) / (np.linalg.norm(a)*np.linalg.norm(b) + 1e-20)
    high = signal.butter(10, rate*.55, fs=hd.RATE, output='sos', btype='highpass')
    diff = signal.sosfilt(high, y-x)
    db = 10*np.log10((np.mean(diff**2)+1e-20)/(np.mean(x*x)+1e-20))
    below = signal.butter(10, rate*.55, fs=hd.RATE, output='sos')
    base = signal.sosfilt(below, y-x)
    low_db = 10*np.log10((np.mean(base**2)+1e-20)/(np.mean(x*x)+1e-20))
    peak = np.max(np.abs(y))
    ok = (corr >= .999 and -.85 <= gain <= 1.01 and -.85 <= whole_gain <= 1.01 and
          peak < .99 and db < -12 and low_db < -12)
    return {'kept': bool(ok), 'correlation': float(corr), 'active_db': float(gain),
            'overall_db': float(whole_gain), 'added_high_db': float(db),
            'changed_low_db': float(low_db), 'peak': float(peak)}


def model(root, device, project):
    """Use the caller's installed Python environment. Only run on explicit request."""
    import torch
    paths = []
    for name, expected in CHECKPOINTS.items():
        path = plain(root / name)
        require(digest(path) == expected, 'Unexpected FlashSR checkpoint ' + name)
        paths.append(str(path))
    require(device == 'cpu' or torch.cuda.is_available(), 'CUDA is unavailable. Use --device cpu.')
    if device == 'cpu':
        torch.set_num_threads(min(torch.get_num_threads(), 2))
    load = torch.load

    def local_weights(path, **kw):
        require(str(path) in paths, 'Unexpected checkpoint request')
        return load(path, map_location='cpu', weights_only=True, mmap=zipfile.is_zipfile(path))

    if project:
        sys.path.insert(0, str(plain(project / 'scripts')))
        import dsp_core
        import sr_models
        with patch.object(torch, 'load', local_weights):
            engine = sr_models.FlashSRRunner(device)
        return lambda raw, category, seed: jk_master(dsp_core, engine, raw, category, seed)
    from FlashSR.FlashSR import FlashSR
    with patch.object(torch, 'load', local_weights):
        engine = FlashSR(*paths).to(device).eval()
    return lambda raw, category, seed: flash_master(torch, engine, device, raw, category, seed)


def jk_master(core, engine, raw, category, seed):
    """Adapter for an existing JK/MotS v2.5 restoration environment."""
    import numpy as np
    samples, rate, bits = core.parse_retail_wav_bytes(raw)
    x = core.resample_exact(samples[:, 0], rate)
    mask = core.compute_active_mask_channels([x])
    a, w = core.k_loudness_channels([x], mask, is_loop=False)
    if np.max(np.abs(x)) < .001:
        return None, {'kept': False, 'reason': 'quiet'}
    profile = 'none'
    if category == 'speech':
        profile = 'mots_other_studio_11k' if rate == 11025 else 'jk1_studio_22k'
    estimate, context = engine.infer_1d(x, rate, orig_bps=bits, seed=seed)
    output, _ = core.splice_and_finalize_channels(
        [x], [estimate], rate, category=category, voice_profile=profile, is_loop=False,
        loop_ctxs=[context], ref_k_act=a, ref_k_whole=w, active_mask=mask)
    active, whole = core.k_loudness_channels(output, mask, is_loop=False)
    result = quality(x, output[0], rate, active-a, whole-w)
    return core.write_canonical_wav_bytes(output[0], seed=seed) if result['kept'] else None, result


def resample(wave):
    import numpy as np
    import soxr
    if wave.bits == 8:
        raw = (np.frombuffer(wave.data, dtype='u1').astype('float64') - 128) / 128
    else:
        raw = np.frombuffer(wave.data, dtype='<i2') / 32768.
    samples = soxr.resample(raw, wave.rate, hd.RATE, quality='VHQ')
    n = wave.target_frames()
    return np.pad(samples[:n], (0, max(0, n-len(samples))))


def windows(x, predict):
    """Center short sounds. Crossfade overlapping estimates for longer ones."""
    import numpy as np
    length = 245760
    overlap = hd.RATE // 2
    pad = min(hd.RATE, max(0, (length-len(x)) // 2)) if len(x) <= length else overlap
    padded = np.pad(x, (pad, pad))
    output = np.zeros_like(padded)
    weights = np.zeros_like(padded)
    for index, start in enumerate(range(0, len(padded), length-overlap)):
        size = min(length, len(padded)-start)
        chunk = np.pad(padded[start:start+size], (0, length-size))
        estimate = predict(chunk, index)
        require(estimate.shape == chunk.shape and np.isfinite(estimate).all(), 'bad model output')
        weight = np.ones(size)
        edge = min(overlap, size)
        if start:
            weight[:edge] = np.linspace(0., 1., edge)
        if start+size < len(padded):
            weight[-edge:] = np.linspace(1., 0., edge)
        output[start:start+size] += weight * estimate[:size]
        weights[start:start+size] += weight
        if start + size == len(padded):
            break
    require(np.min(weights) > 0, 'uncovered window')
    return (output / weights)[pad:pad+len(x)]


def splice(x, predicted, rate, category):
    """Use only a quiet high-pass component where the original has energy."""
    import numpy as np
    from scipy import signal, ndimage
    cutoff = signal.butter(8, rate*.48, btype='highpass', fs=hd.RATE, output='sos')
    band = signal.sosfiltfilt(cutoff, predicted)
    # Limit the added component using 25 ms of local energy from the source.
    def envelope(buf):
        return np.sqrt(np.maximum(0., ndimage.uniform_filter1d(buf**2, 1200)))
    env = envelope(x)
    amount = .115 if category == 'speech' else .087
    add = band * np.minimum(1., amount * env / (1e-8 + envelope(band)))
    add *= np.clip(env / max(1e-8, env.max()*.02), 0, 1)
    y = x + add
    y *= min(1., .98 / max(1e-8, np.max(np.abs(y))))
    return y


def assess(x, y, rate):
    import numpy as np
    active = np.abs(x) > np.max(np.abs(x))*.018
    def change(a,b):
        return 10*np.log10((np.dot(b,b)+1e-20)/(np.dot(a,a)+1e-20))
    return quality(x, y, rate, change(x[active], y[active]), change(x, y))


def flash_master(torch, engine, device, raw, category, seed):
    import numpy as np
    from scipy import signal
    src = hd.parse(raw, retail=True)
    x = resample(src)
    conditioned = signal.sosfiltfilt(signal.butter(8, src.rate*.44, fs=hd.RATE, output='sos'), x)
    peak = np.max(np.abs(conditioned))
    if peak < .001:
        return None, {'kept': False, 'reason': 'quiet'}

    def predict(chunk, number):
        torch.manual_seed((seed+number) & 0x7fffffff)
        tensor = torch.from_numpy(chunk.astype('float32')[None]).to(device)
        with torch.inference_mode():
            audio = engine(tensor, num_steps=1, lowpass_input=False)
        return audio.cpu().numpy().reshape(-1).astype('float64')

    estimate = windows(conditioned * (.5/peak), predict) * (2*peak)
    y = splice(x, estimate, src.rate, category)
    pcm = np.rint(y * 32768.).astype('<i2')
    result = assess(x, pcm / 32768., src.rate)
    return hd.encode(1, pcm.tobytes()) if result['kept'] else None, result


def export_one(render, cache, key, entry, category, tag):
    """Reuse a checked result, or publish one complete recording and its receipt."""
    meta = cache / (key + '.json')
    wav = cache / (key + '.wav')
    data = entry.read()
    require(sha(data) == key, 'disc changed during build')
    if meta.exists():
        row = json.loads(plain(meta).read_bytes())
        require(row['recipe'] == tag and row['source'] == key and row['category'] == category,
                'master recipe mismatch, choose a new cache')
        require((digest(wav) if wav.exists() else None) == row['output'] and
                bool(row['output']) == row['kept'], 'master cache changed')
        return 'cached'
    require(not wav.exists(), 'untracked master in cache, use a new folder')
    payload, row = render(data, category, int(key[:8], 16))
    if payload is not None:
        src, candidate = hd.parse(data, retail=True), hd.parse(payload)
        require(candidate.channels == 1 and candidate.rate == hd.RATE and candidate.bits == 16
                and candidate.frames == src.target_frames() and not candidate.sampler,
                'unexpected output format')
    require(bool(payload) == row['kept'], 'missing rendered master')
    row.update(recipe=tag, category=category, source=key, output=sha(payload) if payload else None)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        tmp = Path(tmp)
        pending = tmp / meta.name
        pending.write_text(json.dumps(row, indent=2, allow_nan=False) + '\n', encoding='utf8')
        if payload:
            (tmp / wav.name).write_bytes(payload)
            (tmp / wav.name).rename(wav)
        pending.rename(meta)
    return 'kept' if row['kept'] else 'studio'


def run(args):
    require(args.limit is None or args.limit > 0, 'use a positive job limit')
    if args.plan:
        cache = None
    else:
        require(args.output, 'supply a private output directory for the WAV masters')
        avoid = [p for p in (args.source, args.jk_tools, args.weights) if p]
        cache = external(args.output, *avoid)
        cache.parent.mkdir(parents=True, exist_ok=True)
    with disc.disc(args.source, cache.parent if cache else None) as table:
        ed, files = disc.identify(table)
        disc.verify_table(ed, files, progress=lambda _: None)
        candidates, counts = jobs(files)
        print(json.dumps({'edition': ed, 'paths': dict(counts), 'unique_candidates': len(candidates)}),
              flush=True)
        if args.plan:
            return
        cache.mkdir(exist_ok=True)
        project = args.jk_tools.resolve(strict=True) if args.jk_tools else None
        weights = project/'weights/flashsr' if project else args.weights.resolve(strict=True)
        tag = ('jk-tools' if project else 'flashsr') + '-1'
        engine = None
        finished = Counter()

        def lazy(data, category, seed):
            nonlocal engine
            if engine is None:
                engine = model(weights, args.device, project)
            return engine(data, category, seed)

        from first_run import exclusive
        with exclusive(cache):
            for index, (key, (entry, category)) in enumerate(candidates.items(), 1):
                result = export_one(lazy, cache, key, entry, category, tag)
                finished[result] += 1
                if index % 10 == 0:
                    print(index, '/', len(candidates), dict(finished), flush=True)
                if args.limit and finished['kept'] + finished['studio'] >= args.limit:
                    break
        print(json.dumps(dict(finished)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='supported PC disc or full verified extraction')
    parser.add_argument('output', type=Path, nargs='?', help='new or resumable private output folder')
    engines = parser.add_mutually_exclusive_group(required=True)
    engines.add_argument('--plan', action='store_true', help='verify originals and count eligible recordings only')
    engines.add_argument('--weights', type=Path, help='local weights for the installed FlashSR inference package')
    engines.add_argument('--jk-tools', type=Path, help='existing JK/MotS v2.5 audio tools project root')
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    parser.add_argument('--limit', type=int, help='stop after this many new candidates')
    for variable in ('OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'OMP_NUM_THREADS'):
        os.environ[variable] = '1'
    run(parser.parse_args())
