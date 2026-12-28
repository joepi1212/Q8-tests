Q8 SWITCH V0.7.3 — AUDIO / DANTE DEVELOPMENT PREVIEW

Preserves the V0.7.2 backup and multiviewer engines and Companion module.
New Audio / Dante tab is independent of Q8 control and does not need FRAME WRITES.
The original audio packet capture exposed audio configuration POST requests, not
an established numerical audio level endpoint. This release does not call those
endpoints or modify any Q8 audio settings.

QUICK START
1. Close V0.7.2, extract this ZIP into a new folder, run START_Q8.cmd.
2. Click Audio / Dante. Connect a Windows network adapter to an authorized Dante
   audio network carrying an EXISTING AES67 multicast RTP transmit flow.
3. Enter that adapter's IPv4 address. Import the flow's SDP file if available,
   or manually enter the actual transmitter IP, multicast destination, UDP port,
   dynamic RTP payload type, sample width (16 or 24 bits), and channel count.
   An SDP without an explicit source filter requires the transmitter IP first.
   The source must be the transmitter's AUDIO network IP, not necessarily the Q8
   management IP. Obtain these values from your audio engineer or flow metadata;
   do not guess. Use only a flow you are authorized to monitor.
4. Click Start monitoring. The panel joins the existing multicast group, measures
   the received signed linear PCM samples, and displays sample peak and RMS in
   dBFS, peak hold, and per-update full-scale sample counts. The channel labels
   are editable locally. Reset peak hold clears the held peaks. Stop leaves the
   group and clears the readings. Closing the app also stops the receiver.
5. No RTP received? Verify the audio NIC IP, sender, flow settings and multicast
   routing/firewall with the audio engineer. Do not disable firewalls or change
   AES67 mode, routing, clock settings or flow configuration on a live show.

SCOPE AND LIMITATIONS
- One explicitly selected IPv4 ASM RTP multicast flow, 48 kHz, L16 or L24,
  dynamic payload type 96–127, 1–8 interleaved channels. No SSM (232/8), encrypted,
  redundant, proprietary Dante or unicast streams. No automatic SAP discovery.
- Receives existing streams only; standard multicast group membership (IGMP)
  can cause switches to forward that multicast traffic to this NIC. No audio
  stream transmission, playback, recording, Dante subscriptions or device writes.
- Source address and payload type are filtered, and SSRC is locked until stream
  inactivity. Use a dedicated known flow/port; Windows wildcard UDP binding
  does not independently verify each datagram's destination multicast address.
  This is a monitoring prototype, not a calibrated or safety-critical meter.
- Packet gaps are observed forward sequence gaps, not an exact network-loss
  estimate. No jitter buffer/PTP/audio playback synchronization is implemented.
- The full-scale count is not a true-peak or intersample clipping detector.
  RMS is computed on received samples per update, not a loudness measurement.
  No data/stale readings are blank, not silence. Silence is shown as −∞ dBFS.
- No direct Q8 audio level telemetry, Q8 channel-to-flow mapping, 64-channel
  simultaneous support, audio Companion feedback or automatic show detection yet.
- Windows Q8/Dante validation is still required. No changes to the original
  Q8 backup and MVR engines, group data or Companion module. If you already use
  the V0.7.2 Companion module, no reinstall is needed.
- This package is still Python/Tk source with the existing Windows MVR helper.
  BUILD_WINDOWS_EXE.cmd builds the intended self-contained Windows EXE on a
  suitable Windows build machine. No final Windows EXE was built in this session.

TESTING IN DEVELOPMENT ENVIRONMENT
Python unittest discover: 79 run, 78 passed, 1 skipped (existing conditional test).
Node Companion tests: 8 passed. Go MVR tests: passed.
Local IPv4 multicast socket test: 7 packets, no gaps, L24 stereo: known half-scale
sample measured -6.0206 dBFS, silent channel -infinity. Not a real Q8 test.
Byte-for-byte comparison confirms q8_core.py, physical_mvr.py, mvr_tab.py,
groups.py, remote.py, Companion main.js/logic.js and mvr-engine.exe unchanged.
