Q8 SWITCH V0.7.5 — Audio meter visibility and discovery diagnostics

Run START_Q8.cmd. Discover your Q8 normally, keep Live refresh on, and open Audio / Dante.
Discovery starts automatically. The upper panel lists compatible existing AES67 streams and the local listening adapter addresses. No additional IP or port entry is required. Click Monitor all discovered or enable Automatically monitor all compatible advertised streams. The latter is opt-in because streams may belong to other devices. Stop all disables automatic monitoring. Audio reception is read-only at the application layer; joining multicast groups does not create a Dante route or change frame configuration.

Actual received-stream meters appear above the Q8 inventory. Green/yellow/red segments are calculated from received PCM, not Q8 status. No current RTP means missing packets; -infinity with received PCM means silence. The lower Q8 input inventory always shows an inactive gray meter for every reported channel, labeled N/A — no samples. It cannot be driven by EDID, mute status or channel enable alone; no verified mapping or direct Q8 audio telemetry is available. Dante RX entries require identifiable frame readback. Stale inventory disappears. An announced AES67 stream name does not establish that it carries a particular Q8 input.

If no compatible streams are announced, check that the PC has a network adapter on the authorized Dante audio network, not only the Q8 control LAN. Existing compatible 48 kHz IPv4 multicast AES67 audio must be available. Native Dante unicast is not automatically accessible. Do not enable AES67, create a transmit flow or reboot any device during a live show. No audio playback or recording occurs.

Existing Backups, Multiviewer and Companion control engine files are unchanged. No Companion reinstall is needed. This is a development ZIP requiring the existing Python environment, not a compiled standalone EXE. Windows hardware validation remains pending.

Test results: 91 Python tests passed, one skipped; eight Companion tests passed. New tests verify unavailable bars, stale inventory removal and opt-in automatic monitoring. Prior tests cover PCM decoding, multicast discovery and flow isolation.
