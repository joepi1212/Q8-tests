V0.6.6 hardware test: start with README_V06.txt. Physical native backup writes are now opt-in. All instructions below are historical notes for earlier versions.

Q8 GROUP CONTROLLER V0.5.0 | Simulator Lab
=======================================

START
Extract the whole ZIP. Run START_Q8.cmd on Windows with Python 3 and Tkinter
(the same prerequisites as V0.2). The app starts in internal demo mode.
No third-party runtime Python packages. Keep PixelFlow 3.0 and Q8 simulator open.
Discover/connect to 127.0.0.1, or use the virtual IP (e.g. 192.168.50.14).
Only virtual devices may be connected/written. Arm simulator writes after
connecting. V0.2's existing switching API paths and virtual-only safeguards are preserved.

SAVED GROUPS
1. Native backup pairs is the default. Advanced > Cropped layer mapping is optional.
2. For cropped layers, map each desired layer to MAIN and BACKUP crops first.
3. Select the rows for a group (Ctrl-click). Click Save selected as group.
4. Name it (e.g. LED WALL). Reuse the same name to update it and retain its ID.
5. Use that group's dedicated MAIN/BACKUP buttons. No per-switch confirmation.
6. ALL NATIVE MAIN/BACKUP combines only saved native groups into one request.
   Advanced layer groups are excluded from global switching.
Groups are saved per simulator serial number, separately from demo groups.
Config: %LOCALAPPDATA%\Q8GroupController\groups-v03.json
Copy the JSON to another PC to transfer profiles for the same virtual serial.
New virtual serials need new groups. Stale saved group identities are rejected.
Live refresh is OFF by default; enabling Companion remote switching automatically polls every four seconds.
Enable it to poll approximately every four seconds when idle; leave it off
while mapping if desired. Switches always refresh and verify readback.
A readback error disarms switching.

COMPANION (same Windows computer)
1. Keep the controller open. Save a group and arm simulator writes.
2. Click Companion setup. Enable Companion remote switching.
3. In Bitfocus Companion add a Generic HTTP Requests connection.
4. Create a POST action using the URL shown for the group and direction.
   Add HTTP header Authorization with value Bearer <token shown in setup>.
   No body required. Copy the actual URL and token, not the placeholder.
5. Create separate MAIN/BACKUP buttons. Toggle is supported only for a
   uniform confirmed group state. It rejects mixed or unknown states.
The token is stored locally and stays the same on restart. Remote switching
must be enabled each session/after connection. The bridge only listens on
127.0.0.1:8765; Companion must run on the same computer in this version.
Keep the token private. If port 8765 is occupied, close the conflicting app.
GET /api/v1/status returns JSON with device, armed, ready, and each group's
state: MAIN, BACKUP, MIXED, UNKNOWN, STALE or OFFLINE. State is last readback.
POST /api/v1/groups/<id>/main or /backup or /toggle returns HTTP 202 and a
job ID; this means queued, not confirmed. GET /api/v1/jobs/<job-id> returns
queued, confirmed or failed. All routes require the Authorization header.
HTTP 409 means disarmed/busy; retry only after checking current state.
Generic HTTP button actions are implemented; native Companion module and
automatic Stream Deck button color feedback are not included yet.

PORTABLE EXE
Run BUILD_WINDOWS_EXE.cmd on a Windows machine with Python and internet.
It creates an isolated environment, installs pinned PyInstaller, runs tests,
and packages dist\Q8_Group_Controller_v0.5.0.exe. Copy that EXE to another
compatible 64-bit Windows machine without Python. Build architecture follows
installed Python. Not built or verified on Windows in this delivery; unsigned
EXE may prompt SmartScreen. Only run your own trusted build.

LIMITS
Experimental simulator-only software, not for live production. No physical
Q8 writes, no auto-failover, no guarantee of same-frame execution. One batch
HTTP request is not evidence of atomic or frame-synchronous switching.
Official simulator compatibility of V0.2 was confirmed by the operator;
V0.3.1 must be tested against the official simulator and Companion locally.
API reference: https://github.com/bitfocus/companion-module-pixelhue-switcher
(src/services/ApiClient.ts, src/config/devices/Q8.ts, src/config/devices/PF.ts,
src/interfaces/SourceBackup.ts).

V0.3.1 MAPPING FIX
Explicit MAIN/BACKUP can initialize mapped layers even if their current source
is not one of the pair. Different crop size ratios are allowed; check that
MAIN and BACKUP framing match visually. Source-only PUTs do not send window
or crop-definition changes. Relevant layer/crop changes still block stale
requests. Updating a mapping updates its saved groups where valid. Existing
V0.3 profiles and Companion URLs are retained. Use Export diagnostics if a
switch fails; the JSON contains source/layer details, mappings and recent
logs, not the authentication token. Review before sharing.
22 automated tests passed, including simulated batch PUT/readback. The
official PixelFlow simulator has not been tested with this release here.

V0.4
Native switching is the default. Cropped-layer mapping and diagnostic export
are in Advanced. Operator view opens a separate compact native group panel;
keep the main app open. Pair rows label native crop-ID pairs as crop, and
other pairs as full (a full-source pair may also feed cropped layers).
GET /api/v1/groups/<id>/status and /api/v1/groups/all/status return last
readback state plus online/ready/remote_enabled fields. Use live refresh
for feedback after changes made outside the app. Polling is not frame timing.
All global controls now target saved native groups only, including existing
Companion all/main and all/backup URLs. Existing config and token retained.
Generic HTTP integration only: no dedicated Companion module or automatic
button colors in this build. Windows EXE build script included, not a compiled
EXE. Official simulator and Companion testing remains to be done locally.

V0.4.1
In Companion setup, click Copy Companion Header and paste the entire JSON
into the Generic HTTP POST action Header field. Copy ALL MAIN URL and
Copy ALL BACKUP URL are separate buttons. Use identical header and body
for both actions. Duplicate the working MAIN action and change only its URL.
Controller log records POST results and rejected GETs without credentials.
401=authorization; 404=endpoint/group; 409=busy/disarmed; 202=queued.
A queued command is not a confirmed Q8 switch; check subsequent log/readback.
Simulator-only restrictions retained. Official Companion test pending.

V0.5.0 — dedicated Companion local module (test build)
----------------------------------------------------
1. Close previous controller; run START_Q8.cmd. Connect simulator, save native
   groups, arm simulator writes and enable Companion remote switching.
2. Install Node.js 22 LTS if necessary, then run INSTALL_COMPANION_MODULE.cmd.
   This installs the pinned Companion SDK from npm and tests module logic.
3. In Companion launcher settings (gear > Developer), set Developer modules
   path to the extracted companion-modules folder (NOT the inner module folder).
   Restart Companion. Add Q8 Group Controller under Connections (not Modules).
   Intended for Companion 4.1+ with support for API 1.13/node22 local modules.
4. In controller Companion setup click Copy Module Token. Paste the raw token
   into the new Companion connection's Module token field, port 8765. Save.
5. Open Presets for the connection; drag ALL MAIN, BACKUP or TOGGLE onto
   buttons, or choose individual groups. Each preset contains an action AND
   Live text and color feedback. Existing Generic HTTP buttons remain usable.
   For an existing button, add Live text and color feedback from this module,
   select its group and function. Remove competing text/color feedbacks.
6. Change sources directly in PixelFlow; allow the controller's 4-second
   readback polling plus the module's 1-second polling. Offline/stale state
   never shows LIVE. Polling may briefly make controller busy; retry explicit
   MAIN/BACKUP if rejected. Toggle is rejected for mixed states.
   Keep both programs running on the same computer. No physical Q8 writes.

Testing limitations: SDK installation and Companion runtime were not available
in the build environment. JavaScript logic, HTTP and mocked SDK tests run
without SDK installation. This is an unpacked developer module, not an official
store release. Windows EXE still requires local build and validation. Do not
use on a live show until tested. Do not share module token.
