Q8 SWITCH V0.7 — MULTIVIEWER INTEGRATION TEST BUILD

This is the V0.6.6 physical/native backup controller plus a new Multiviewer tab.
The switching engine, group storage, HTTP bridge and Companion module are byte-identical to V0.6.6.

INSTALL / TEST
1. Close Q8 Switch V0.6.6 and the separate Q8 Multiviewer Manager before launching this build. Do not run both MVR managers together (they share a preset file). Extract into a NEW folder. Keep the known-good V0.6.6 folder.
2. Run START_Q8.cmd (development launcher requires Python 3/Tkinter). No need to reinstall the Companion module.
3. Discover your Q8 as usual. Use Switching for existing native backup controls.
4. Choose Multiviewer in the top navigation. It shows independent MVR 1 / 2 schematics from current frame readback, not video. Enable Live refresh in Settings for updates.
5. On a physical Q8 the MVR tab is deliberately read-only. MAIN/BACKUP writes remain available through Switching if explicitly armed. Do not treat hardware MVR recall as tested.
6. For simulator recall, start the original MVR Research simulator (serial virtual1797011578425), discover via 127.0.0.1, choose the correct existing preset project (manual dropdown) and enable SIM WRITES. The original Go engine independently checks the simulator identity before capture/recall/undo. Other simulator identities are read-only for MVR. Native backup operation is not affected by this MVR restriction.
7. Capture current, enter a name, then recall with the per-preset button. Undo uses the original recovery snapshot. Legacy presets can be adopted only on the original simulator. Rename/Delete operate on saved metadata. Do not operate PixelFlow or another MVR manager concurrently during recall. An in-progress recall may take time; turning off SIM WRITES is not a cancellation of an already initiated MVR transaction. If a recall fails, refresh and use Undo before another recall. Count changes may temporarily blank the selected MVR; use matching templates for first tests.
8. A MATCH label compares the supported properties read back from the device, not a native PixelFlow preset ID. Existing presets remain in %APPDATA%\Q8MultiviewerManager\state.json (back it up). Backup groups and token remain in %LOCALAPPDATA%\Q8GroupController.

SCOPE AND LIMITS
- Uses the original MVR v0.5 Go source from the user's library with its write endpoint and screen guards preserved. A private stdin/stdout bridge adds no web server. The compiled Windows x64 helper is included; Python launches it without a separate window. The same application busy flag serializes MVR work and native backup requests.
- MVR 1 (4096) / MVR 2 (4097) and layer type 8 / scene 2 are based on the original capture and engine. On physical Q8, verify that the read-only view matches the actual Multiviewer outputs. If no windows appear, do not infer the MVR is empty without checking PixelFlow.
- Original MVR engine restores supported window/source/aspect/border/UMD properties only. Screen templates, resolution, background, audio, freeze, z-order and unverified properties are not restored. No native PixelFlow MVR preset import, no MVR Companion actions yet. The schematic uses a 1920x1080 reference (scaled to contain reported windows).
- The current project selection is manual, not automatic PixelFlow filename readback. Active Program display and full PixelFlow-inspired redesign are deferred; existing approved interface is retained. No PVW window added.
- No live hardware or Windows runtime verification of the integrated tab was possible here. Test on a bench system. Preserve V0.6.6 as known-good fallback.

FINAL WINDOWS EXE
The Windows x64 MVR helper is already cross-compiled. BUILD_WINDOWS_EXE.cmd bundles it plus the existing Companion SDK into a one-file PyInstaller build. This script needs Python, npm/Node and internet on the BUILD computer only. The workflow .github/workflows/windows-release.yml builds the same executable and performs a Windows launch smoke test. End users of a successfully built EXE should not need Python/Node/npm/Go; Companion and PixelFlow themselves are optional external programs. The top-level Windows EXE is not compiled in this Linux environment. This ZIP is a development build, not the final dependency-free EXE.
