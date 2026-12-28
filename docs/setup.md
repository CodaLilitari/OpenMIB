# Set up OpenMIB on Windows

**Bring a complete, unmodified UK English or Italian PC 1.00 disc.** Setup reads the disc on your computer. It builds a private Windows player and generates the HD packs you select. It never starts the CD installer. There is no game download.

## First run

Use x64 Windows 10 version 1903 or later, including Windows 11, with the built-in .NET Framework 4.8 and `tar.exe`. Keep at least 4 GiB free on the local application data drive for setup. Reserve more space for a second language, replacement packs or another build. Use short local paths outside any Git checkout for outputs.

1. Download **[OpenMIB-Windows-x64.zip](https://github.com/CodaLilitari/OpenMIB/releases/latest/download/OpenMIB-Windows-x64.zip)**. Compare its SHA-256 with the [release notes](https://github.com/CodaLilitari/OpenMIB/releases/latest). Extract the ZIP. Compare `Get-FileHash .\OpenMIB.exe` in PowerShell with `OpenMIB.sha256` and run **OpenMIB.exe**. The launcher is unsigned.
2. On a fresh computer the launcher asks before downloading its private Python window runtime (23 MB). The second prompt covers the remaining tools. The combined download is about 219 MB. No system Python, Visual Studio, WSL, GPU model or administrator installation is required.
3. Choose **Image…** or **Folder…**. For a folder, select the root containing `MiB.exe`, the data, original driver DLLs, art, audio and movies. A partial hard-drive installation can be missing disc files. You can also drop the image onto the launcher in Explorer to preselect it.
4. Use **Original** for the stock presentation or **Enhanced** for all four local enhancements. You can mix the individual options. Leave **Play after setup** checked to start automatically. Click **Set up OpenMIB**.
5. Allow several minutes for extraction, translation, compilation and testing. **Details** opens the current log. The old installation stays active until its replacement passes the checks.
6. Reopen the same launcher to **Play**. Keep the installed game files. Keep the original disc as a backup in case the verified files need to be restored. Use **+ Set up a disc** for the second edition. Select the edition on the player screen.

Supported images are single data track Joliet ISO, raw IMG or BIN, a simple same-directory CUE starting at sector zero, or a ZIP containing a single supported image. The reader handles 2048-byte user sectors and the observed 2352-byte raw layouts. It checks the contents, so renaming a different edition will not make it compatible. The demo, other localizations, repacks and modified assets are outside this recipe.

## Choose the presentation

| Control | Options |
| --- | --- |
| Display | 640×480, 1280×960 or fullscreen. F11 toggles fullscreen. F12 changes scaling. Ctrl + Windows releases the mouse. |
| Final picture | Original, **Detail** for 2× final filtering, or **Lift shadows** for a brighter variant. This includes the composited scene. |
| Movies | **Cubic** scales the 320×240 frames to 1280×960 during playback. Original timestamps and frame holds remain intact. No converted movie library is needed. |
| Textures | **Filtered pages** builds 269 palette-aware 256×256 pages per edition. **Custom + filtered** becomes available after an artwork import. |
| Sound | Original 44.1 kHz mix, 48 kHz mixer alone, **Studio** for the complete SoXR bank or **Local masters** after import. The 48 kHz path also handles movie sound. |

**Enhanced** selects Detail, Cubic, Filtered pages and Studio. It never runs a neural model. **Original** turns all four enhancements off and keeps the display size. Missing standard packs can be built automatically on Play. Select **Manage packs…** to rebuild explicitly, open the artwork catalog, or add your own replacements. Building a new pack leaves the previous one in place until verification passes.

- **Custom artwork** takes the parent of `Art`. Match the paths and dimensions in **Artwork catalog**. See the [artwork examples](media.md#supply-your-own-hd-artwork) for backgrounds and cels.
- **Local WAV masters** takes a directory of 48 kHz, signed PCM16 WAVs named by SHA-256 of the full original WAV. Matching channel count and exact duration are mandatory. The rest use Studio conversion. The [optional restoration recipe](restoration.md) can prepare those files in an existing audio environment.
- **Compare audio** appears in Manage packs after a sound bank is installed. Search by filename or filter the list. The audition uses the selected recording's PCM in memory. **Original**, **Studio** and **Local master** restart the clip at the beginning. A single pass plays even for loops. Only versions present for the clip can play. This comparison is independent of the in-game mixer.
- **Verify files** checks the complete working copy, the player files, all installed packs and a short boot into the menu. The boot test uses temporary saves. **Save folder** opens the selected edition's save area.

## What the recipe does

[The recipe](../data/setup.json) holds file counts, byte totals and group digests plus sizes, URLs and SHA-256 hashes for 13 tool packages. There are no game bytes in it. The [disc reader](../tools/disc_setup.py) selects runtime files, relocates the two matching driver DLLs and checks every selected file against its group. It hashes the sorted normalized path, a zero byte, the lowercase SHA-256 hex digest of the file and a newline for each record. [Core file hashes](../data/editions.json) provide an additional check. Unrelated disc files, including development material and installers, stay on the disc.

| Edition | Runtime files | Bytes | WAV | AVI | 3D pages |
| --- | ---: | ---: | ---: | ---: | ---: |
| UK English | 3,567 | 554,469,792 | 903 | 44 | 269 |
| Italian | 3,720 | 576,400,091 | 896 | 44 | 269 |

The [local build](../tools/build_windows.py) uses Vespera's [mib-recomp da401d2](https://github.com/CodaLilitari/mib-recomp/commit/da401d22994a96a0b50da1287ceddc291597d5af) and our tested fork of sp00nz's [PCRecomp 1e52b91](https://github.com/CodaLilitari/pcrecomp/commit/1e52b912c765e875af082d49f9aef6f91f95cbce). OpenMIB supplies the native readers and media integration. The reference still runs the game, including the original 3D renderer and save writer. Setup uses a private working copy, checks the expected addresses and source revisions and compiles with two workers. It tests a movie opening, the menu and an Options click and checks that the native copy ran without fallback or mismatch. That is a startup test. It does not establish that every level can be finished.

Both source archives include their full commit in the filename. Older files such as `reference.zip` and `pcrecomp.zip` can stay in the download cache. The launcher selects tools by the recipe digest. Rebuild an existing installation to use the refreshed reference. The previous installation remains available for rollback.

PCRecomp now handles Windows drive prefixes and switching back to an active DirectDraw flip chain. The local build checks both source hashes and leaves those files unchanged. The boot check requires the [matching edition](reference.md#select-the-reference) and current dispatch count for new installations. Verification and restore also recognize the previous counts for earlier recipes.

Original game files and locally translated code stay private. The public launcher embeds a [list of OpenMIB source files](../tools/package_windows.py) and draws its own interface. Its downloads are development tools and libraries only. Keep extracted data, translated players, caches, built packs and captures outside Git. The game disc is never uploaded. Treat diagnostic logs as private because they can contain local paths.

## Storage and recovery

Open `%LOCALAPPDATA%\OpenMIB` to find these folders.

| Location | Contents |
| --- | --- |
| `en` and `it` | Per-edition `current.json` points to the active numbered installation. Each includes `game`, `player`, `artwork.json`, `packs` and `ready.json`. |
| `saves\en` and `saves\it` | Independent write overlays including `SAVES`. Back up these folders before changing computers. |
| `logs`, `choices.json` | Session logs and the last selected presentation for each edition. |
| `updates.json`, `updates` | Optional update settings and separately installed launchers. |
| `downloads`, `runtime`, `tools`, `launcher` | Cached tools, private runtime and launcher source. |

**Previous installation** in Manage packs switches back to a verified earlier installation when available. It checks that installation before changing the selection. [Automatic release checks](updates.md) are optional. Updating the launcher leaves your local build in place. In the new version, choose **Updates… → Rebuild player** to recompile from the installed originals. Do not mix save overlays or copy loose Art or Audio directories into them.

If a download fails verification, move just the reported archive out of `downloads` and retry. A persistent mismatch needs a reviewed recipe update. If a file group fails, select the complete original disc. Close other running instances before installing or changing packs. Shorten paths if compilation reports a long path. For controller, rendering or sound problems, test Original first, then enable one option at a time.

## Development builds

For work since the latest release, [download the source](https://github.com/CodaLilitari/OpenMIB/archive/refs/heads/main.zip), extract it and double-click **OpenMIB.cmd**. Keep that folder together. Signed-in GitHub users can also download the **OpenMIB-Windows-x64** artifact from a [successful main build](https://github.com/CodaLilitari/OpenMIB/actions/workflows/ci.yml?query=branch%3Amain+is%3Asuccess). These builds display **development**. The updater cannot tell whether their code is ahead of a tagged release.

## Build a launcher or prepare offline

With Python 3.10+ and Tk on x64 Windows, run these from the source root. The example uses new output folders outside the checkout. The public launcher needs no game files at build time.

```powershell
$Work = Join-Path $env:LOCALAPPDATA 'OpenMIB-build'
python -B Setup.pyw --check
python -B tools/package_windows.py "$Work\Online"
```

For an offline machine, prepare the pinned tools on a connected Windows PC. The third-party packages carry their respective terms. Keep the resulting kit for local use.

```powershell
python -B tools/prepare_windows.py --download --cache "$Work\Cache" --dest "$Work\Tools"
python -B tools/package_windows.py "$Work\Offline" --offline-cache "$Work\Cache"
```

Keep `kit` next to the offline `OpenMIB.exe`. Alternatively put the 13 complete, correctly named archives in `%LOCALAPPDATA%\OpenMIB\downloads` before first use. With a prepared runtime, `OpenMIB.exe --check` exercises a hidden setup window and exits without reading a disc or launching gameplay. Check mode never requests downloads. A missing runtime returns code 2.
