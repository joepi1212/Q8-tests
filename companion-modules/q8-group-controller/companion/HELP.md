# Q8 Group Controller (independent local module)
Run V0.5 on the same computer, connect your virtual Q8, save native groups, arm simulator writes and enable Companion remote switching. Copy **Module Token** (not the JSON header) from Companion setup into the connection. Port 8765. Drag MAIN, BACKUP or TOGGLE presets from the connection's preset list. Feedback is based on device readback, not button presses. ALL targets saved native groups only. MIXED needs explicit MAIN or BACKUP. Physical devices remain disabled. Polling is not frame synchronization.

## Embedded input audio (Q8 Switch 0.7.7)
Use **Embedded audio availability (not level)** for colored status/text, or **Embedded input audio state** with AUDIO_LOST or VIDEO_LOST for conditional feedback. Choose the current frame's physical input and channel. AVAILABLE only means the Q8 reports an embedded channel, not actual audio amplitude. Offline or stale data returns UNKNOWN. No audio actions or routing changes are implemented.
