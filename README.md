# VLCKit without GPL code

Builds `MobileVLCKit.xcframework` (iPhone, iPad), `TVVLCKit.xcframework` (Apple TV) and `VLCKit.xcframework` (Mac) from
[VideoLAN's VLCKit 3](https://code.videolan.org/videolan/VLCKit), leaving out or replacing every part whose source is under
the GPL. What remains is LGPL-2.1-or-later or more permissive. This is an unofficial build; VideoLAN has nothing to do with it.

Each [release](../../releases) holds the frameworks and the **complete source** they were built from: VLCKit and VLC with
all patches applied, every bundled library, and this recipe. Questions or requests for the source: open an issue.

## What is different from VideoLAN's build

| Part | Change | Effect |
|---|---|---|
| Yadif deinterlacer | the same filter from FFmpeg's LGPL `vf_yadif.c` | none, the output is identical |
| FFmpeg arm64 `ac3dsp`, `crc` | FFmpeg's own portable C code is used | none for playback: AC-3 *encoding* and one checksum are slower |
| ZVBI `packet-830`, `pdc`, `exp-vtx` | small replacements, no broadcaster clock or recording labels | none, VLC never asks for them |
| RTP/RTSP output, dummy interface, syslog logger, rotate filter, mono and Dolby Surround mixers | left out | those features are missing |
| LAME | left out | no MP3 encoding (playing MP3 still works) |
| Processors | arm64 only, Macs also Intel; macOS 11 or newer | no Intel simulator, no 32-bit devices |

The patches are in `patches/`. They go on top of VideoLAN's own patches.

## Building

On a Mac with Xcode 26 and GNU make 4.4 (`brew install make`): `scripts/build.sh ios`, `tvos` or `macos`. Or run the *Build VLCKit* workflow, which also (on Linux, from the saved build, so this part can run again by itself):

1. reads the linker's list of every object file in the framework, finds the source of each and all headers it includes, and
   fails if any is GPL-only (`scripts/check_licences.py`);
   Then it writes the privacy manifest Apple asks for, from the system calls the binary really makes (`scripts/privacy_manifest.py`);
2. packs the frameworks with their source;
3. publishes a release, if you tick the box.

To update: change `versions.env`, keep the VLC commit equal to `TESTEDHASH` in VLCKit's build script, and rebase the patches.

## License

The patches carry the license of the files they change. Everything else here is LGPL-2.1-or-later, see `COPYING.LIB`.
