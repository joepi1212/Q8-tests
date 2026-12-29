Q8 SWITCH V0.8.2 — LOCAL AES67 PACKET LAB

NEW: See README_V082.txt for 32 real UDP loopback test channels, automatic
flow discovery and packet loss / silence / clip / disconnect scenarios.
The ordinary V0.8.1 live audio monitor and Companion controls are preserved.

Start normally with START_Q8.cmd or without frame discovery using START_OFFLINE.cmd.
Existing backup switching, multiviewer presets, original frame discovery, embedded
input availability, capture replay and the offline simulator are unchanged.

LIVE AES67 RX (no Q8 needed)
1. Connect to the permitted audio LAN. Open Input Audio and enable Optional network audio.
2. Select a compatible advertised multicast AES67 flow or import its SDP, then Monitor selected.
   Auto-monitor all compatible advertised streams is optional (may include unrelated devices).
   No native Dante routing or subscriptions are created, and no Dante Virtual Soundcard is required
   for these compatible multicast receive flows. Native unicast Dante is NOT decoded here.
3. Each received PCM channel has peak, RMS and hold in dBFS, plus an RX state:
   SIGNAL = valid PCM, LOW = RMS below -60 dBFS, SILENT = digital zero samples,
   CLIP = full-scale sample detected (latched 2.5 seconds for Companion),
   WAITING = no samples yet/currently, NO PACKETS = previously received, but timed out,
   ERROR = receiver error, STALE = publication/sample status not current.
   No numeric levels are shown when samples are unavailable. The local bridge expires
   stale RX feedback even if the GUI stops publishing.
4. For Companion, install/update the bundled module through the existing setup button.
   Add Received AES67 peak level and state or Received AES67 channel state feedback.
   Choose the channel after monitoring a real compatible flow. The existing embedded input
   and BACKUP/MVR feedback and actions remain. Audio-only feedback never authorizes
   a backup switch, even if the module indicates the audio connection is working.
5. Export audio diagnostics locally if needed. This includes received-audio status,
   not PCM recordings. Do not share private diagnostic files on public GitHub.

Tests cover 32 distinct channel identities with decoded test PCM, not physical throughput.
Live network operation, DVS/WDM/ASIO, native Dante unicast and direct Q8 audio level
retrieval still require validation; Q8 carrier availability is not a level measurement.
The offline lab is never included in received-audio Companion feedback.

BUILD
GitHub Actions is configured to rebuild the private MVR bridge from Go source,
install exact Companion dependencies via npm ci, run Go/Node/Python tests, build
a standalone Windows x64 EXE, smoke-launch it with startup discovery disabled,
and upload the executable and SHA256 checksum. The EXE is not code-signed.
The development branch does not replace the V0.8.0 main baseline.
Windows runner validation is required before declaring the new EXE ready.
Build machine: Windows, Python 3.12, Go 1.24+, Node 22.20+ (or supported Node 26),
and normal package registry access. Run BUILD_WINDOWS_EXE.cmd.
End users of the generated EXE do not need these development tools.
Previous release details: README_V080.txt.
