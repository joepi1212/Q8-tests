Q8 SWITCH V0.8.2 — LOCAL AES67 PACKET LAB

No Q8 frame, Dante network, special drivers or Virtual Soundcard needed for the
local packet test. The existing offline SIM CH lab and recorded replay remain.

1. Start Q8 Switch normally or use START_OFFLINE.cmd from the source folder
   (suppresses automatic startup frame discovery). Leave the Q8 disconnected,
   frame/simulator writes OFF and Companion OFF.
2. Open Input Audio, enable Offline lab, and click 32-channel local packet test.
   The separate window starts the test. Four flows are discovered automatically;
   32 meters should show reference tones with varying known levels.
3. Select Low signal, Digital silence, Clipping, Packet dropout, or Disconnect.
   Digital silence has valid packets; Disconnect becomes NO PACKETS after the
   receiver timeout. Select Reference tone to recover without reconnecting.
   Reset peaks clears the receive peak history. Stop and close ends the test.
4. Closing the Offline lab, switching away from Input Audio, connecting a Q8
   or enabling writes/Companion closes the test automatically at the next UI tick.

WHAT IS REAL
- The test transmits actual SAP/SDP announcements and RTP/PCM datagrams through
  OS IPv4 multicast sockets. Four 8-channel streams share a UDP port. L16 and
  L24 are both exercised at 48 kHz, nominal 1 ms packets, with known 1 kHz tones.
- The same production SAP parser, destination-aware UDP receiver, RTP PCM decoder
  and peak/RMS state logic receive and analyze them. The test does not inject
  samples into the meter. Independent per-flow destinations are verified.
- Local test streams use loopback only, TTL 0, a private multicast range, and an
  ephemeral private discovery port instead of production UDP 9875. The production
  SDP parser and monitor bank reject test streams. Test provenance is separate
  and cannot be exported as live audio through Companion or normal diagnostics.
- Test dropout and sender scheduling skips are displayed independently. The first
  sent packets occur before automatic joins; totals are not a certified loss
  percentage. Scheduling is best effort, not a precision PTP or real-time audio
  transport certification. No physical network or proprietary Dante reception is
  verified here. No sound is output. Do not route any test flow to a show system.

VALIDATION
Run python -m unittest test_aes67_packet_lab -v for loopback and GUI tests.
The GUI test needs a desktop display; Linux dummy displays are supported.
The Windows build now uses the Python 3.12 selected on PATH by setup-python
instead of the generic py -3 launcher. The previous runner selected a Python
version incompatible with pinned PyInstaller 6.12.0. The exact 3.12 version
family is checked before compiling, and regression tests run before packaging.
The Windows standalone executable still requires a successful CI build/smoke
test. See GitHub Actions; the main V0.8.0 baseline remains unchanged.

NEXT
Measure sustained 32-channel throughput and latency separately; add configurable
alarms, 24-hour soak testing, and reconnect tests for changing physical adapters.
Validate direct HDMI/DP/SDI audio metering on Q8 when hardware is available.
Test compatible real AES67 sources later; do not infer native Dante sample support.
See README_V081.txt for existing live monitoring and Companion feedback.
