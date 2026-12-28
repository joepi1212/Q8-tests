Q8 Switch V0.6.6 — physical Q8 native switching test

IMPORTANT: Use only on a frame/output cleared for switching. This is a hardware-test build, not a production-certified release. No physical frame has been switched in development. Physical writes default OFF, and the application never automatically changes sources on connection. Disconnect/reconnect, failed readback, stale feedback, and disarming invalidate pending physical commands. An already transmitted command cannot be recalled. Only the native source-backup PUT endpoint is enabled on physical Q8s; experimental layer-source writes remain disabled. The existing simulator functionality and Companion module are retained.

1. Close the previous Q8 Switch. Extract this package separately and run START_Q8.cmd using your existing Python installation. No Companion reinstall needed.
2. Enter the physical IP (your recent frame: 192.168.0.176), Discover frame. Confirm the displayed frame and pair names. Leave FRAME WRITES and COMPANION OFF until ready.
3. In Configure groups, choose Native backup pairs, Clear, select ONE non-air manual backup pair, Save selected as group. Make sure the backup input is valid in PixelFlow. Close Settings and enable FRAME WRITES. Press that group's BACKUP button and verify actual outputs and PixelFlow, then MAIN. Do not test ALL until all selected outputs are cleared. Switch off FRAME WRITES when done.
4. If all pairs are cleared, save the three native pairs together as a new group. Use its MAIN/BACKUP controls. Check each output. Enable COMPANION only after desktop switching succeeds; use the already installed module and test its group-specific buttons.
5. If any switch fails, don't repeat blindly: disarm, inspect actual output and PixelFlow, refresh, and export diagnostics from Settings. No automatic write retry. A group switch uses one HTTP PUT and then verifies source state; HTTP timing and readback do not prove same-video-frame switching.

Test results: 51 Python tests (desktop tests under Xvfb), 7 Node tests passed using mock devices/local HTTP. No actual hardware write or Windows executable build performed here. This ZIP is the Python development version, not a dependency-free Windows EXE; BUILD_WINDOWS_EXE.cmd and the Windows CI workflow remain included. The module files and existing group/token paths are unchanged. No V0.7 program-monitor changes are included in this hardware-validation build.

Previous release notes follow.

Q8 Switch V0.6.5 — physical frame read-only discovery test

NEW: physical Q8 discovery (model ID 29974) and read-only backup/crop/interface/layer retrieval. Virtual simulator switching is unchanged. Physical writes are blocked in the UI, Companion command path, Device.switch and Device.api. Connect using the frame IP. If connection succeeds, status shows PHYSICAL Q8 • READ ONLY and the frame name. If it fails, record the exact popup or Settings diagnostic log. No need to reinstall the Companion module. Tested with mock hardware responses and desktop regression tests, not a physical Q8.

Previous release notes follow.

Q8 Switch V0.6.4 — interface development preview

This is the Python source preview, NOT a compiled Windows EXE. It retains the V0.5.7 simulator-only control backend and Companion module. The user confirmed V0.5.7 switching and feedback work. The control engine is unchanged. V0.6.4 removes only diagnostic presets from the Companion module; this release has not yet been tested with the official simulator or Windows.

Main screen: saved groups, active MAIN/BU buttons, global native-group MAIN/BU and toggle. Main screen top row includes SIM WRITES and COMPANION toggles (red OFF, green ON), a small Setup shortcut next to COMPANION, and an editable frame/simulator IP field with Discover frame. Gear → Settings contains refresh, demo mode, live refresh, source selection, group management and diagnostics. Both toggles start OFF; simulator reconnect resets them. Operator opens a compact second panel. The traffic-light dots are decorative; standard Windows titlebar controls remain available. Saved groups and tokens remain in the original per-user location.

Development preview: extract in a separate folder and run START_Q8.cmd on an existing Python/Tkinter installation. Close prior controller first to avoid local port conflict. Enter the frame/simulator IP on the main screen and click Discover frame, then enable SIM WRITES and COMPANION on the main screen and create or reuse saved groups. Keep the installed Companion module or use INSTALL_COMPANION_MODULE.cmd only on a development machine.

Release packaging: BUILD_WINDOWS_EXE.cmd builds the single-file x64 Windows executable with Python/Tkinter and the installed Companion module SDK bundled. It requires Python, Node.js/npm and internet on the BUILD machine only. The included GitHub Actions workflow builds on a Windows runner, runs tests, smoke-tests launch, and uploads the executable. Neither build method has run in this Linux environment. The packaged app's Settings → Install bundled Companion module copies the bundled module to a user-selected developer modules folder, with a backup of an existing module; quit Companion before deploying, configure that folder in Companion, restart. Companion and PixelFlow remain separate optional products, not bundled. The controller can run without either in internal demo mode. Physical Q8 writes remain locked out. Actual simulator, Windows EXE and Companion integration need local validation.

V0.6.3: internal demo groups are no longer loaded, saved, or published to Companion. Connect to an official simulator before saving a group. Legacy demo profile data remains untouched on disk; real device profiles are preserved. Companion receives no custom demo presets and rejects remote switching in demo mode. Previously dragged Companion buttons are not deleted automatically; remove those obsolete buttons manually. The built-in ALL presets remain available and report offline while disconnected.

V0.6.4: removes Q8 TEST SIMPLE and Q8 TEST LAYER presets. The Q8 Controls category contains only global and saved-group MAIN, BACKUP and TOGGLE presets. To update an existing Companion developer module, quit Companion and run UPDATE_COMPANION_PRESETS.cmd. The updater preserves the module manifest, SDK dependencies, module ID, actions and feedback IDs. Existing test buttons dragged onto a page must be deleted manually.
