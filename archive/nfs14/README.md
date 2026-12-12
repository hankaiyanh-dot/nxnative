# NFS Hot Pursuit Remastered on macOS

This is a source archive of the retired Switch 1.0.3 (v196608) experiment for title `010029B0118E8000`. The patches preserve the work as it stood in November 2026. The branch inherits the [nxnative MIT license](../../LICENSE). Its parent is the published [M6 SSAA validation](../../dm/games/010029B0118E8000/README.md).

## Previously published work

| Subject | Original revision in this fork |
| --- | --- |
| Roadsters Reborn route, setup and first M6 observations | [3d5c723](https://github.com/hankaiyanh-dot/nxnative/commit/3d5c7238cc18130a99caf858a5f967b5b22da9d1) and [later benchmark notes](https://github.com/hankaiyanh-dot/nxnative/commit/e5925f6bf7db23f4cce0f5217f8c34aa587811d9) |
| Early sampler experiment | [86d9ac6](https://github.com/hankaiyanh-dot/nxnative/commit/86d9ac6b2820ab2765d3b3ab754f8937f8ace3a5) |
| Internal resolution and combined trials | [f0b5cb3](https://github.com/hankaiyanh-dot/nxnative/commit/f0b5cb32d6c1bedd6e2cac418256f4d9b098f088) and [1c05623](https://github.com/hankaiyanh-dot/nxnative/commit/1c0562322fac125e92c800f3e31ebd0327f6e64b) |
| SSAA resolve, toggle and visible validation pair | [a0e8f7d](https://github.com/hankaiyanh-dot/nxnative/commit/a0e8f7d01ed5f1144e24a9ba8a332ebc3300f3ff), [4460075](https://github.com/hankaiyanh-dot/nxnative/commit/44600758a87b358c9fd52ba7179ec9d16a9c4c4a) and [b61d8ad](https://github.com/hankaiyanh-dot/nxnative/commit/b61d8ad5fa5390fdb782640653454c9b00acf813) |

The original proposal is [seedds/nxnative#706](https://github.com/seedds/nxnative/issues/706). The benchmark submission is [#852](https://github.com/seedds/nxnative/pull/852). The graphics experiments were separate.

## Renderer sources

* [01-texture-filter.patch](renderer/01-texture-filter.patch) captures the changes from b61d8ad to the local revision `19ae400eee33c089a0e57aae866c690ec47b3198`. It adds opt-in anisotropic filtering, trilinear and relative LOD controls, plus policy and Metal fixtures.
* [02-presentation-aa.patch](renderer/02-presentation-aa.patch) follows patch 01. It preserves the uncommitted renderer and synthetic checks for both Metal encoder paths. The presentation modes are mutually exclusive. FXAA and SMAA operate on the cropped, orientation-corrected output and can soften the HUD. SMAA uses a luma edge pass, orthogonal search and blend weights, then neighborhood blending. It omits diagonal and corner processing.
* [early-downsample.patch](renderer/early-downsample.patch) is a separate historical alternative based on f0b5cb3. It preserves the 48-byte crop parameter layout, integer tap approximation and synthetic downsampling checks. The box filter credits [Xipzer's PR #345](https://github.com/seedds/nxnative/pull/345). The internal scaling integration credits [Amost- in PR #405](https://github.com/seedds/nxnative/pull/405).

The two main patches were checked in sequence against their Git base. The independent patch was checked separately. The resulting source blobs matched the original files. These checks did not compile or execute the software.

### Attribution and external data

Patch 02 carries the original MIT notices for the MacNativeGames contributors and jhaizhou. Its adapted shader is based on [MacNativeGames at edb17ab](https://github.com/ly05010419/MacNativeGames/blob/edb17ab98543c6cfcbc473928f6783741d9452d5/games/odyssey/third_party/d2r_gfx/gfx/nvn/odyssey_gfx_present.inc). The provenance note in the patch records the original layout and hashes. The two unmodified SMAA headers remain external, together with their complete [license](https://github.com/ly05010419/MacNativeGames/blob/edb17ab98543c6cfcbc473928f6783741d9452d5/games/odyssey/third_party/smaa/LICENSE.txt). Credit for SMAA belongs to Jorge Jimenez, Jose I. Echevarria, Belen Masia, Fernando Navarro and Diego Gutierrez (2013).

| File under dm/gfx/msl/smaa in the experiment | Public source and Git blob |
| --- | --- |
| AreaTex.h | [6c8a00b65cf797083b50407646c5a2598c827bc6](https://github.com/ly05010419/MacNativeGames/blob/edb17ab98543c6cfcbc473928f6783741d9452d5/games/odyssey/third_party/smaa/AreaTex.h) |
| SearchTex.h | [9a65bba90d378d3d4bc43a746d142935c8f28fb0](https://github.com/ly05010419/MacNativeGames/blob/edb17ab98543c6cfcbc473928f6783741d9452d5/games/odyssey/third_party/smaa/SearchTex.h) |
| LICENSE.smaa.txt | [dbce0e6bc8574fd9c8e3eb0500b04243bc1a42d6](https://github.com/ly05010419/MacNativeGames/blob/edb17ab98543c6cfcbc473928f6783741d9452d5/games/odyssey/third_party/smaa/LICENSE.txt) |

## Launcher and analysis

[launcher](launcher/) keeps the final SwiftUI settings and Python supervision design, including saved-launch, argument, isolation and stop handling checks. It supersedes the earlier texture-only UI. The three shared Swift files are represented by [a delta](launcher/swift-settings.patch) against `dm/mac/Launcher.swift`, `dm/ios/Sources/LauncherRow.swift` and `dm/ios/Sources/LauncherSettings.swift` at b61d8ad, each using its basename. The three reconstructed files were compared byte for byte with the experimental UI. Root paths in the launcher sources were replaced with `/EXAMPLE`.

This is a historical source snapshot. The packaging scripts expected a private build layout, a local host and module manifest, a provenance file and license copies from the paths above. No installation package or local runtime is included.

[analysis](analysis/) retains frame pacing, resource accounting, reference image and comparison tools. The former per-run inputs, private paths and installed dependencies are excluded. The provisional region template is distinct from the final static comparison regions. See [measurement scope](measurements/README.md) and the [numeric summaries](measurements/m6-nov05.tsv) for interpretation.
