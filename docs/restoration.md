# Local speech and effects restoration

For a complete 48 kHz bank, choose **Studio** in the [Windows player](setup.md). It uses the disc recordings, very high quality SoXR resampling and linked peak control. That option requires no separate model, network service or graphics hardware. Use **Original** to compare.

The optional [restoration tool](../tools/restore_audio.py) is a separate experiment. A model can estimate upper frequencies. It can also invent noise or alter a consonant. Listen to the result before deciding which version to keep. The tool works from the complete original disc or its verified working copy. All audio processing stays on your machine.

## Inspect and prepare

Run these commands from a source checkout with Python 3.10 or newer. Supply your actual paths. `--plan` uses the standard library, verifies the selected disc and lists counts without importing PyTorch or writing a pack.

```bash
python3 -B tools/restore_audio.py "$DISC" --plan
```

The standalone recipe uses an existing installation of [FlashSR inference](https://github.com/jakeoneijk/FlashSR_Inference/tree/2292814a7ef74f61a5479c8d96e653d2f90f369d) and its compatible PyTorch environment. See the [authors' paper](https://arxiv.org/abs/2501.10807) for the model. The script also uses NumPy, SciPy and python-soxr. Review the upstream terms and dependencies before preparing that environment. Make the upstream `FlashSR` and `TorchJaekwon` packages importable, for example by working in that environment with its source root on `PYTHONPATH`. Point `WEIGHTS` at the directory with `student_ldm.pth`, `sr_vocoder.pth` and `vae.pth`. The recipe checks all three SHA-256 hashes before loading. OpenMIB supplies neither upstream code nor weights, and the launcher does not fetch either.

Start with one clip, then repeat without the limit to resume. Use a new directory outside any checkout. CPU is the default. A full CPU run may take a long time. Use `--device cuda` only in a compatible environment.

```bash
python3 -B tools/restore_audio.py "$DISC" "$MASTERS" --weights "$WEIGHTS" --limit 1
python3 -B tools/restore_audio.py "$DISC" "$MASTERS" --weights "$WEIGHTS"
```

For an existing local JK/MotS v2.5 audio restoration environment, an alternative adapter uses the project's `scripts/dsp_core.py`, `scripts/sr_models.py` and `weights/flashsr`. Run this with that project's interpreter and a separate output folder. It uses the profile-aware splice from that project. It never needs a JK or MotS game file.

```bash
"$JK_PYTHON" -B tools/restore_audio.py "$DISC" "$OTHER_MASTERS" --jk-tools "$JK_TOOLS" --limit 1
```

Each distinct input is keyed by the SHA-256 of the complete source WAV. A JSON receipt records the recipe, acceptance decision, quality measurements and output digest. Repeating the command checks existing receipts and skips completed jobs. A changed recording, altered output, conflicting recipe or untracked WAV stops the run. If interrupted between writing a WAV and its receipt, move the unmatched file aside and rerun. Use a new cache when changing model environments. Devices and numerical libraries can produce different samples even with a fixed seed.

## Install and compare

Open **Manage packs… → Local WAV masters**. Select the folder containing the hash-named WAVs, then **Build pack**. The launcher checks the selected edition, builds a full bank and activates it after verification. For Linux use `--masters` with [the sound bank builder](media.md#make-an-optional-sound-bank). To leave out an unsatisfactory recording, import a separate folder containing only the masters you accept. Keep the original cache intact for resumption.

Both recipes keep recognized effects and dialogue separate. The standalone path keeps the resampled signal, adds a locally limited high-pass estimate and crossfades overlapping 5.12-second inference windows. Both reject timing and format changes, low-band correlation below 0.999, excessive active or overall gain change, peaks at 0.99 or higher, and excess low- or high-band changes measured independently. Rejected clips, music, loops, stereo material, ambiguous names and very short sounds stay on the Studio path. The bank builder also checks the source channel count, sample count and loop points.

Choose **Manage packs… → Compare audio** to hear individual clips. Filter to **Local masters** or **Studio only** to check which recordings received restoration. Build both banks if you want a three-way comparison. The tool checks the original and selected replacements, displays their waveform and plays unmodified PCM with a corrected WAV header in memory. It exports no clips.

## Measurements on the two supported discs

| Edition | Total WAV paths | Candidate paths | Distinct candidates | Local masters used | Studio fallback |
| --- | ---: | ---: | ---: | ---: | ---: |
| Italian | 896 | 690 | 682 | 688 | 208 |
| UK English | 903 | 699 | 668 | 697 | 206 |

These are measurements from the local JK/MotS workflow and a second audit of its renders. The two editions together yielded 1,321 unique candidates. Of those, 1,269 voices and 50 effects passed. One effect failed the correlation check and another exceeded the high-band limit. The two rejections apply to both languages. The distinct counts account for byte-identical duplicates by hash, including aliases that have a different filename.

The packaged Studio recipe covers all 1,799 paths without restoration. The experimental standalone model recipe uses a different splice. Its accepted population can differ. Counts describe which recordings were processed, not a listener preference test. Do not publish the generated banks or caches.
