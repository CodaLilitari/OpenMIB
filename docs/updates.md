# Updating OpenMIB on Windows

**Automatic checks start off.** Open **Updates…** in the setup or player window. **Check now** makes one request and leaves your preference alone. To check on normal launches, tick **Check automatically on launch**. Clear it any time.

## When a release is available

1. **Details** shows the tag, release location, destination and expected SHA-256. **Back** dismisses the offer. There is no download until you choose **Install and open**.
2. The launcher checks the release again before downloading. A changed offer stops the installation. It verifies the length and GitHub SHA-256 of the ZIP, the two expected filenames, the executable checksum and the version and layout of the embedded source archive.
3. The verified copy goes in `%LOCALAPPDATA%\OpenMIB\updates\<tag>\OpenMIB.exe`. It opens separately. Keep your old launcher and use the new one for future starts. **Versions folder** opens the folder of installed updates. Pin the copy you want to use. You can also install a [release](https://github.com/CodaLilitari/OpenMIB/releases) manually in a fresh folder.
4. If the release changes the player, open the **new launcher**, select your edition and choose **Updates… → Rebuild player**. Allow 4 GiB of free space. Your installed original files are checked again. There is no need to insert the disc unless those files are incomplete. Repeat for each language you play.

The new player is tested with temporary saves before activation. Standard packs are regenerated from the originals. Verified imported artwork and local master banks are copied forward. Reimport them if you want to apply a newer processing recipe. The prior installation remains available in **Manage packs… → Previous installation**. Both builds share the same edition's save area. Back it up before changing versions.

A side-by-side launcher uses the matching tools in local app data if present. If you only have a private offline kit, you can copy the verified executable under a **new filename** beside the existing `kit` directory. A different tool recipe can require a new kit. A failed check or download leaves the installed player usable. The [setup guide](setup.md) covers obtaining tools and recovering incomplete installations.

## Network and versions

The check reads the [public release list](https://api.github.com/repos/CodaLilitari/OpenMIB/releases?per_page=100) without signing in. It sends no disc data, local paths, saves or installed languages. Enabled checks run in the launcher after installation, 24 hours after the last successful check. They skip setup, image preselection and self-test. A failed background check stays quiet. The checkbox and timestamp live in `%LOCALAPPDATA%\OpenMIB\updates.json`. There is no scheduled task, resident updater or in-game polling.

The [checker](../tools/updates.py) examines up to 100 entries, ignores drafts and unrelated tags, and sorts versions numerically. Stable launchers accept only later stable releases. Previews can take later previews or stable releases. Unversioned source builds and main-branch artifacts display **development** and can offer either. Development builds have no release ordering. A commit or Actions build does not itself trigger an update.

The updater trusts GitHub and the project account. The [release asset digest](https://docs.github.com/en/rest/releases/assets#get-a-release-asset) and internal checksum check the download. They do not provide independent publisher authentication. The Windows launcher is unsigned.

## Packaging the next release

The [Windows packager](../tools/package_windows.py) embeds an exact version in a build copy of `data/release.json`. Use the intended **vX.Y.Z** tag for a stable release or **vX.Y.Z-preview.N** for a GitHub prerelease. The last number starts at one. For a local test outside the checkout, use a fresh directory and a test version.

```powershell
$Out = Join-Path $env:LOCALAPPDATA 'OpenMIB-test-preview'
python -B tools/package_windows.py $Out --version v0.0.0-preview.1
Get-FileHash "$Out\OpenMIB-Windows-x64.zip"
python -B tests/test_updates.py -v
```

- For publication, build from the intended commit with the real tag. Upload only **OpenMIB-Windows-x64.zip** as the updater asset. It must contain exactly `OpenMIB.exe` and `OpenMIB.sha256` at the root and fit within 16 MiB. The versioned command makes and checks that ZIP. Do not include a private kit, translated player, assets or packs.
- Match the tag and GitHub prerelease flag. Confirm the release asset is uploaded and exposes the expected SHA-256 in the release API. Test the real offer and handoff from an older launcher in a separate profile when the release exists.
- Ordinary CI builds and exercises a versioned fixture, then attaches only the unversioned launcher and checksum to the main workflow. It does not publish a tag or a release.

The confirmation flow and side-by-side layout follow [OpenMKSF's updater](https://github.com/CodaLilitari/OpenMKSF/blob/main/docs/updates.md). The automated tests use synthetic release metadata and local packages.

## First live update

The [v0.1.0 release](https://github.com/CodaLilitari/OpenMIB/releases/tag/v0.1.0) was exercised separately on Windows. In an isolated installation the development build's automatic check found the release. The verified download opened the new window after approval. A second launch check within the day stayed quiet. The installed version reported no newer compatible release. Rebuilding the UK player, rolling back and returning to the new player preserved a 528,751-byte New York save and the verified imported sound bank. This test used the installed originals and an existing local tool kit.
