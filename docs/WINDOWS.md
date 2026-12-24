# Windows port (separate build, Vulkan + D3D12)

A dedicated Windows x86_64 build of Heavenly Sword (`BCUS98132`) kept separate
from the macOS (Metal) and Android (arm64 Vulkan) trees:

- **Build entry point:** `windows/CMakeLists.txt` (analogous to `android/CMakeLists.txt`)
- **Runtime setup:** `port/hs_windows.cpp` (analogous to `port/hs_android.cpp`)
- **Scripts:** `tools/windows/setup_deps.ps1`, `tools/windows/build.ps1`, `tools/windows/run.ps1`

## Renderer: Vulkan by default, D3D12 selectable

The Windows build compiles **both** the Vulkan RSX backend (reused from Android/Linux,
with a native Win32 window via `VK_KHR_win32_surface` and run-time `vulkan-1.dll`)
and the toolkit's D3D12 backend:

- Default: `PS3_RENDERER=vulkan`
- Fallback / comparison: `PS3_RENDERER=d3d12` (or `.\tools\windows\run.ps1 -Renderer d3d12`)

## Windows-specific Vulkan improvements (separated from Android)

The Android Vulkan backend carries mobile/Adreno-specific workarounds
(`VK_SUB_BATCH_MAX=32`, `VK_RP_MERGE_WIDE_MAX=1`, `PS3RECOMP_VK_PIPE_GUARD`,
`PS3RECOMP_VK_SWAPCHAIN_MAX_H`). None of those run on desktop Windows GPUs.
Instead, the Windows Vulkan path enables desktop-oriented optimizations:

1. **5-slot async draw batching + persistent descriptor cache (`VK_DRAW_BATCH_ASYNC=1`, `VK_DRAW_BATCH_MAX=1024`, `VK_DRAW_BATCH_SLOTS=5`)**:
   The batch slots share a split UBO ring (32 MB a slot) so `VK_DESC_CACHE` stays active
   across all of them (95%+ descriptor hit rate) and deferred destruction tracks
   slot age safely, overlapping CPU recording of batch N+1 with GPU execution
   of batch N (`frame_time = max(CPU, GPU)` instead of `CPU + GPU`).
   A battle's frame takes two submissions, so with two slots its present waited
   ~6 ms for the GPU; `VK_DRAW_BATCH_SLOTS=2` goes back to that. Past three
   slots, freeing a texture or a target meets an unfinished batch less often
   (chapter 2 vista: 44.9-46.3 -> 46.5-46.8 fps with five). Each slot holds
   176 MB of rings; the toolkit allows up to six.
2. **Smart high-resolution scaling (`PS3_RES_SCALE=auto|1.5|2|3|4`, `PS3_RES_SCALE_SMALL=native`, `PS3_RES_SCALE_BIG=fit`)**:
   Matches the Metal backend's per-target scaling rules: keeps small luminance
   chain targets at guest size (preventing dark exposure at 1.5×/1080p) and
   caps Heavenly Sword's 2560×1440 scene target to the scaled display size
   (cutting 4K/3× GPU pixel load in half instead of allocating 7680×4320).
3. **Native Win32 present thread (`PS3RECOMP_RSX_PRESENT_THREAD=1`)**:
   Implemented with Win32 `SRWLOCK`, `CONDITION_VARIABLE`, and `CreateThread`
   in `libs/video/rsx_present_thread.h`, moving swapchain acquire, blit, and
   `vkQueuePresentKHR` off the RSX FIFO walker thread.
4. **Direct present-thread swapchain blit**:
   `vk_pt_show()` blits the staged frame directly into the swapchain image
   instead of routing through `s_vk.color`, preserving full `PS3_RES_SCALE`
   resolution and post-processing (`PS3_AA=smaa`, `PS3_SHARPEN`, `PS3_VIBRANCE`,
   `PS3_CONTRAST`) when the present thread is active.
5. **Resizable BAR / SAM VRAM buffers (`VK_HOST_DEVICE_LOCAL=1`)**:
   On Windows discrete GPUs (NVIDIA, AMD, Intel), vertex/index/uniform rings
   and the 256 MB persistent vertex cache (`VK_VBUF`) prefer
   `DEVICE_LOCAL | HOST_VISIBLE | HOST_COHERENT` memory when exposed, keeping
   hot geometry in VRAM without extra staging copies. (`VK_HOST_DEVICE_LOCAL=0`
   turns it off.)
6. **Render-pass `LOAD_OP_CLEAR` (`VK_RP_CLEAR_OP=1`) & narrow barriers (`VK_NARROW_BARRIERS=1`)**:
   Deferred clears begin render passes with `VK_ATTACHMENT_LOAD_OP_CLEAR`
   enabling hardware fast-clear, DCC, and HiZ compression on desktop GPUs, and
   external subpass dependencies are scoped to fragment/attachment/transfer
   stages instead of `ALL_COMMANDS_BIT`.
7. **In-place dynamic texture updates (`texture_upload_ordered = 1`), O(1) sampler hash table, and VS constant dedup**:
   Avoids destroying/reallocating `VkImage`s on dynamic texture updates,
   replaces O(N) sampler scans with O(1) hashing, and skips redundant VS
   constant uploads to the UBO ring.
8. **Atomic Vulkan pipeline cache persistence (`vk_pipelines.bin`)**:
   Uses `MoveFileExA(..., MOVEFILE_REPLACE_EXISTING)` on Windows so driver
   pipeline caches update cleanly across runs (POSIX `rename()` fails with
   `EEXIST` on Windows).
9. **Per-Monitor DPI Awareness v2 & `PS3_ASPECT=auto`**:
   `port/hs_windows.cpp` enables Per-Monitor DPI v2 and exposes physical
   monitor dimensions (`hs_windows_screen_px` / `rsx_vulkan_screen_px`) so
   fullscreen/borderless runs render at native pixels without Windows scaling
   blur and automatically adapt to ultrawide or 16:10 displays.
10. **Optional low-latency VRR tearing (`PS3RECOMP_VK_TEARING=1`)**:
    With `PS3_VSYNC=0` and `PS3RECOMP_VK_TEARING=1` (`-Tearing` in `run.ps1`),
    the swapchain prefers `VK_PRESENT_MODE_IMMEDIATE_KHR` over `MAILBOX` for
    G-Sync / FreeSync monitors.
11. **Batched texture layout transitions & 256 MB guest thread stack**:
    New textures join the open draw batch (`VK_INIT_BATCH=1`) instead of
    stalling the GPU mid-frame, and the main PPU thread reserves a 256 MB stack
    on Windows to match macOS and Android.

12. **FIFO method runs (`GCM_ENGINE_RUNS=1`)**:
    The FIFO walker hands a run of vertex-constant or microcode words to the
    engine at once. A battle uploads ~30,000 constant blocks a frame.
13. **Vertex textures**:
    Programs that sample a texture in the vertex stage get it, on their own
    descriptor bindings.
14. **Top-left reads of larger targets (`PS3RECOMP_ENG_SUBRECT=1`)**:
    A texture that names a render target's memory with the target's pitch
    but a smaller size reads that target's top-left corner, as RSX does.
    Chapter 4 opens on a split screen (an 864x576 main view and a 384x470
    inset). Its passes used to bind the whole target, so for ~5 s both views
    shrank into a corner and stale white memory filled the rest of the screen.
15. **Fragment program analysis reused across addresses (`PS3RECOMP_ENG_PROG_REUSE=1`)**:
    Before each draw the game copies its fragment program into a ring, so
    the draw engine's per-address memo missed on every draw and walked the
    program again (size, structural hash, sampled units): about 5% of the
    RSX thread. The memo now reuses what it found for a recent program whose
    instruction blocks read the same at the new address. The vertex
    program's input walk is kept with its identity memo too. Chapter 2
    vista: 44.3-44.8 -> 46.3-49.0 fps, same image.
16. **Descriptor cache eviction by view (`VK_DC_EVICT=1`)**:
    Textures and targets are freed every frame. Each freed image view used
    to empty the whole descriptor-set cache. With async batches that can only
    be marked, so the next flush waited for every batch on the GPU, on two
    frames in three: about 1.3 ms of the RSX thread a frame in chapters 1
    and 2. Now only the sets that name the view are dropped (the toolkit
    knob the Resistance and inFAMOUS 2 ports use). Chapter 2 vista:
    45.4-45.8 -> 47.8-48.2 fps.
17. **Colour target image pool (`PS3RECOMP_VK_TARGET_POOL=4`)**:
    Two of the game's targets are re-created every frame, one alternating
    its format, the other its size (about 96 releases a second). Each
    release destroyed an image and freed its memory, and each create
    allocated a new one: kernel calls worth ~7% of the RSX thread. Released
    images now wait in a small pool for the next target of the same format
    and size. The reused image goes through the same commands as a new one
    (from UNDEFINED, cleared, then seeded from guest memory). Chapter 2
    vista: 47.1-47.2 -> 48.7-49.2 fps.
18. **Word-wise pipeline keys (`PS3RECOMP_ENG_FAST_KEYS=1`)**:
    Every draw hashed about 300 bytes of pipeline identity and render state
    through byte-serial FNV-1a, one multiply per byte: 3.5% of the RSX
    thread. The keys only live in memory, so they are now mixed eight bytes
    at a time (multiply plus xor-shift). File names (texture dumps and
    replacement packs) keep FNV. Chapter 2 vista: 49.6-50.0 -> 50.3 fps,
    same image.
19. **Rounding mode from a thread-local (`PS3RECOMP_SPU_RZ_TLS=1`)**:
    Lifted SPU float blocks asked MXCSR whether round-toward-zero was on,
    once per pass. STMXCSR waits for the SSE operations ahead of it, so a
    hot loop drained its pipeline every iteration: a quarter of the
    longest chapter 5 battle job (b2bca4270516), the one the main thread
    waits on with only one or two lanes busy. The run now records the mode
    in a thread-local when it sets MXCSR (lifted sources built with
    `SPU_FD_RZ_TLS`, MSVC only). Chapter 5 battle: 21.4-21.6 -> 21.8-21.9
    fps, same picture.

## Building on Windows

1. Open an **x64 Native Tools Command Prompt for VS 2022** (or PowerShell with
   Visual Studio build tools in the environment) with LLVM (`clang-cl`),
   CMake 3.20+, Ninja, Python 3.10+, and the LunarG Vulkan SDK installed.
2. Verify prerequisites:
   ```powershell
   .\tools\windows\setup_deps.ps1
   ```
3. Lift the SPU code (once, and again after a change to the SPU lifter).
   `tools/rebuild.sh spu` is zsh; this is its Windows equivalent:
   ```powershell
   python tools\windows\lift_spu.py
   ```
   Do not skip it or lift the job modules by hand: without the extra entry
   points it passes, large parts of the Havok jobs fall back to the SPU
   interpreter and a battle runs at ~3 fps.
4. Build (using your already-lifted `recompiled/BCUS98132` and `port/spu`):
   ```powershell
   .\tools\windows\build.ps1 -AllowFull
   ```
   If your Vulkan SDK does not include `glslang-config.cmake`, pass a local
   glslang source tree (the same one used for Android):
   ```powershell
   .\tools\windows\build.ps1 -AllowFull -GlslangSource C:\deps\glslang
   ```
5. Run:
   ```powershell
   .\tools\windows\run.ps1 -Fullscreen -ResScale 2 -Aniso 16
   ```

The build targets AVX2 + FMA (`HS_WINDOWS_CPU`, default `/arch:AVX2`; Intel
since 2013, AMD since 2015). The SPU and VMX helpers use fused multiply-adds
everywhere and fall back to a much slower software form without them. For an
older CPU, configure with `-DHS_WINDOWS_CPU=`.

### Profile-guided build (optional)

`tools\windows\pgo.ps1` builds with a profile recorded while playing, as
`tools/android/pgo.sh` does on Android:

```powershell
.\tools\windows\pgo.ps1 generate   # instrumented game in build\windows-x64-pgogen
# play the heavy scenes with it for a few minutes (counters saved every 15 s)
.\tools\windows\pgo.ps1 merge      # cache\pgo\raw\*.profraw -> cache\pgo\hs.profdata
.\tools\windows\pgo.ps1 use        # the normal build with that profile
```

On a Ryzen 5 5600 the prologue battle at x2 went from 23.4-24.8 to
26.4-26.7 fps on average. The profile describes the lifted code: record it
again after a new lift. `build.ps1 -ConfigureOnly` goes back to the plain build.
The instrumented build needs about 0.8 GB more disk, and each run writes a
0.5 GB counter file until it is merged.

## Launcher

The launcher (`launcher/`, Tauri) also builds and runs on Windows. It starts
`build\windows-x64\port\HeavenlySwordRecomp.exe` from this checkout; installing
and recompiling from its window remain macOS-only.

```powershell
cd launcher
npm ci
npx tauri build        # src-tauri\target\release\bundle\nsis\*-setup.exe
```

The setup installs for the current user and needs no administrator rights.

Optional overrides can also be placed in `<repo-root>/env.txt` (`VAR=value`
per line, `#` comments), matching the Android layout.
