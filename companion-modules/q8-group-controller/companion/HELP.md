# Q8 Group Controller (independent local module)
Run Q8 Switch v0.8.3 on the same computer, connect your Q8 or simulator, save native groups, arm simulator writes and enable Companion remote switching. Copy **Module Token** (not the JSON header) from Companion setup into the connection. Port 8765. Drag MAIN, BACKUP or TOGGLE presets from the connection's preset list. Feedback is based on device readback, not button presses. ALL targets saved native groups only. MIXED needs explicit MAIN or BACKUP. Physical switching requires verified native pairs and FRAME WRITES enabled. Polling is not frame synchronization.

## Embedded input audio (Q8 Switch 0.7.7)
Use **Embedded audio availability (not level)** for colored status/text, or **Embedded input audio state** with AUDIO_LOST or VIDEO_LOST for conditional feedback. Choose the current frame's physical input and channel. AVAILABLE only means the Q8 reports an embedded channel, not actual audio amplitude. Offline or stale data returns UNKNOWN. No audio actions or routing changes are implemented.

### Received AES67 monitoring (controller V0.8.1+)
Add the new **Received AES67 peak level and state** or **Received AES67 channel state**
feedback. The channel list appears only after the controller has added an actual
compatible receive flow. SIGNAL, LOW, SILENT, CLIP, WAITING, NO PACKETS, ERROR
and STALE reflect received PCM or its availability, not Q8 input mappings.
This feedback can work with no Q8 connected; backup switching remains
disarmed/unavailable in that case. No new audio actions or audio routes.
