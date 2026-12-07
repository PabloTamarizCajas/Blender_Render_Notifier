# Render Notifier (Blender)

Zero-dependency Blender 4.2+ add-on that sends Telegram push notifications and plays an audio alert when a render finishes or is cancelled, reporting machine name, `.blend` filename, frame count, and elapsed time.

## Video

Demo video link will be added here.

## Features

- **Zero External Dependencies**: Uses Python's standard library (`urllib.request`, `threading`, `winsound` on Windows, with macOS/Linux sound fallbacks).
- **Persistent Render Handlers**: Tracks render start time, frame count, completion, and cancellation across any `.blend` file without blocking Blender's UI.
- **Telegram Setup & Chat ID Detection**: Paste a `@BotFather` token (masked in UI), send any message to the bot, and click `Detect Chat ID` to store preferences.
- **Audio Alert Modes**: `Chime + System Sound`, `Loud Alarm (3 Repeats)`, or `System Sound Only`.
- **Optional Multi-Machine Sync**: Set `Shared Config JSON` to a synced/network file to share the Bot Token and per-hostname machine labels across workstations or render nodes.
- **Render Properties Panel**: Toggle Telegram/Sound alerts, view the last render summary, and trigger a test notification from `Properties > Render > Render Notifier`.

## Installation

### Blender 4.2+ (Extension)
1. Download the release `.zip` (or compress the repository folder as `render_notifier.zip`).
2. Open `Edit > Preferences > Get Extensions`.
3. Open the top-right menu (`Install from Disk...`) and select the `.zip` file.

### Manual Folder Install
1. Copy `render_notifier` into your Blender add-ons directory:
   - Windows: `%APPDATA%\Blender Foundation\Blender\<version>\scripts\addons\`
   - macOS: `~/Library/Application Support/Blender/<version>/scripts/addons/`
   - Linux: `~/.config/blender/<version>/scripts/addons/`
2. Restart Blender and enable **Render Notifier (Telegram + Sound)**.

## Telegram Setup

1. Open `@BotFather` in Telegram, send `/newbot`, and copy the **Bot Token**.
2. In Blender, open `Edit > Preferences > Add-ons > Render Notifier` and paste the **Bot Token**.
3. Open your bot in Telegram and send any message (e.g., `Hi`).
4. Click `Detect Chat ID`, then click `Test Notification & Sound`.

## License

GNU General Public License v3.0 (GPL-3.0). See [LICENSE](LICENSE).

## Author

Pablo Tamariz — Character Rigger, Character Animator, Technical Animator
- Portfolio: https://pablotamariz.com
- GitHub: https://github.com/PabloTamarizCajas
- LinkedIn: https://www.linkedin.com/in/pablotamariz
- ArtStation: https://www.artstation.com/pablotamariz
