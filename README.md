# Q8 Switch

Windows desktop controller for grouped main/backup input switching, multiviewer presets, and **read-only audio monitoring**.

## Development branch: V0.8.2

- Adds a 32-channel localhost-only AES67 transmitter and real UDP packet test.
- Preserves the working V0.8.0 controller and offline lab.
- Adds per-channel received AES67 PCM telemetry, independent of Q8 availability.
- Separates signal, low level, digital silence, clipping, missing packets, receiver errors and stale data.
- Companion can display received peak level and channel state without enabling switch commands.
- Source-based Windows build with tests, smoke launch and downloadable executable/checksum artifact.

## Run

Use `START_Q8.cmd` for the usual controller or `START_OFFLINE.cmd` for offline testing with Python installed. See [V0.8.2 packet lab instructions](README_V082.txt), [V0.8.1 notes](README_V081.txt) and [original offline lab instructions](README_V080.txt).

In Input Audio → Offline lab → **32-channel local packet test**, four synthetic AES67 flows are announced and received via real OS UDP multicast on loopback only. No Q8, network adapter configuration, virtual soundcard, or live Companion feedback. Select reference tone, low signal, silence, clip, loss or disconnect and recover.

The audio monitor accepts supported, already advertised or explicitly imported AES67 multicast streams. It does not implement proprietary native Dante unicast reception, write routing, or claim direct Q8 level readings from carrier status. Offline generated levels are always labeled simulated. No raw Wireshark captures or show projects are required in this repository.

## Build and validate

The [Windows build workflow](.github/workflows/windows-release.yml) is intended to run on pull requests, main pushes, tags or manual dispatch once available. It runs the Go MVR tests and rebuilds the bridge, installs locked Companion dependencies, runs the Node/Python tests, packages the standalone executable and uploads a SHA256 checksum. The Windows build must pass before the candidate is considered release-ready.

## Next steps

1. Validate the corrected Windows build and test a known real AES67 sender separately from the local packet lab.
2. Validate multiple streams and sustained 32-channel receive performance.
3. Investigate a supported native Dante sample source separately from discovery, without mandating Dante Virtual Soundcard.
4. On a physical Q8, verify a real input amplitude telemetry endpoint using controlled high/low audio levels.
5. Keep hardware writes opt-in and the old working build available as a rollback.

Do not commit local project/state files, credentials, device diagnostics or actual network captures.
