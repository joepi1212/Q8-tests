Q8 SWITCH V0.7.1 — PHYSICAL MULTIVIEWER TEST BUILD

Keep V0.7 and the hardware-tested V0.6.6 in separate folders as fallbacks.
This is a Windows Python/Tk source release with the original compiled simulator
MVR helper. The combined standalone EXE has not been compiled on Windows.

1. Close the old Q8 Switch, extract this ZIP to a new folder, run START_Q8.cmd.
2. Discover the physical Q8 by its actual IP. Open Multiviewer. Confirm both
   banks and use the manual Preset project field (e.g. the actual show name).
3. Use a bench or otherwise cleared Q8. Arm FRAME WRITES. Capture current MVR 1
   as a named preset. Change one existing window's position in PixelFlow and
   capture a second preset. Recall either preset with one click. Verify MVR 2,
   Program and MAIN/BU state remain unchanged. Repeat on MVR 2.
4. Undo recall restores the previous supported layout. Disarm when finished.
   If a recall fails, inspect the frame and recovery before retrying.

Physical recall supports existing enabled windows only, with the same window IDs
and source/crop definitions. Source, aspect, geometry, border and UMD attributes
are compared with readback. Creating/deleting windows, differing window counts,
screen-level settings and native PixelFlow preset import are not implemented for
hardware. This is not an atomic operation; several attribute writes may be needed.
The controller checks identity/boot, arm state, target membership, other layers,
source definitions and native backup relationships between writes. A change or
error stops the operation and retains a recovery snapshot, but cannot guarantee
that hardware applies commands exactly as expected. No automatic retries of writes.
Physical presets are stored separately under %APPDATA%\Q8MultiviewerManager\physical-<serial hash>.
Simulator presets and original engine are retained. Project selection is manual;
select the correct bank for each show. The display is a schematic, not live video.

OPTIONAL COMPANION UPDATE (after desktop validation)
Close Companion completely. Run UPDATE_MVR_COMPANION.cmd, select the existing
working q8-group-controller folder, and restart Companion. The script backs up
main.js and leaves existing SDK, module ID, manifest, token and buttons untouched.
Enable COMPANION and FRAME WRITES. Select the project on the Multiviewer tab.
New Multiviewer presets appear when physical presets exist in the selected bank.
Drag a preset onto an unused button. Green MATCH means the supported attributes
and IDs match current readback, not necessarily every device setting. No match
or stale/offline feedback is not proof of an active preset. Existing MAIN/BU
presets continue using the existing routes. MVR requests share the controller's
serialized command queue. HTTP POST /api/v1/mvr/<preset-id>/recall uses the same
Bearer token as the backup controller. GET /api/v1/status lists mvr_presets.

Validation: 66 Python tests passed (including native bridge test), 8 JavaScript
tests passed with mocked Companion SDK, original Go suite passed. Physical MVR
writes and actual Companion 5.1.4 rendering/actions require user validation.
The original q8_core.py backup engine is unchanged. The source package requires
Python on the development/test computer. BUILD_WINDOWS_EXE.cmd remains available
for a Windows build machine. Project name auto-detection and PGM display pending.
