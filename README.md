# Q8 Switch 0.8.3

Windows x64 controller for Backups and Input Audio. Use PixelFlow to manage multiview presets. This build leaves previously saved layouts on disk and has no multiviewer controls or helper.

## Running

Download the Windows artifact from Actions, extract the ZIP, and run Q8_Switch_v0.8.3.exe. The executable includes its Python runtime and the Companion module. Start with writes disarmed. Verify the target frame, source mapping, and feedback before arming.

* Backups supports saved groups, confirmed MAIN and BACKUP feedback, and the local simulator. Physical switching requires verified native pairs.
* Input Audio shows embedded channel availability separately from measured AES67 receive levels. Use the offline lab for simulated meters, recorded replay, or a local 32-channel packet test.
* Companion users should update the module from controller settings and restart Companion. Remove old multiview recall buttons. Review diagnostic exports for local addresses and channel names before sharing.

## Building and testing

Use Python 3.12 x64 and Node.js 22.20 or later within the 22.x line. On Windows run BUILD_WINDOWS_EXE.cmd from a clean checkout. The script installs locked Companion dependencies, runs the regression suites and creates a one-file GUI executable in dist. Set Q8_DISABLE_AUTO_DISCOVERY=1 for offline testing.

For packet lab instructions see README_V082.txt. Earlier version notes describe historical builds.
