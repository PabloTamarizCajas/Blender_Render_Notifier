bl_info = {
    "name": "Render Notifier (Telegram + Sound)",
    "author": "Pablo Tamariz",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "Edit > Preferences > Add-ons > Render Notifier | Properties > Render",
    "description": "Sends Telegram notifications and plays an audio alert when a Blender render completes or is cancelled, including machine name, .blend file, frame count, and elapsed time.",
    "warning": "",
    "doc_url": "https://github.com/PabloTamarizCajas/Blender_Render_Notifier",
    "tracker_url": "https://github.com/PabloTamarizCajas/Blender_Render_Notifier/issues",
    "category": "Render",
}

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, StringProperty
from datetime import datetime
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request

# Global render session state
_render_state = {
    "start_time": 0.0,
    "frames_rendered": 0,
    "is_rendering": False,
    "last_summary": "No render completed in this session yet.",
}

HOSTNAME = socket.gethostname()
LOCAL_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "render_notifier_config.json")


def get_addon_prefs(context=None):
    if context is None:
        context = bpy.context
    if not context or not hasattr(context, "preferences"):
        return None
    addons = context.preferences.addons
    key = __package__ if __package__ else __name__
    if key in addons:
        return addons[key].preferences
    for k, v in addons.items():
        if k.endswith("render_notifier") or k.endswith("Blender_Render_Notifier"):
            return v.preferences
    return None


def format_duration(seconds):
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{seconds:.1f} sec"
    total_sec = int(round(seconds))
    hours, remainder = divmod(total_sec, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    return f"{minutes}m {secs}s"


def _get_config_paths(shared_config_path=""):
    paths = []
    custom = (shared_config_path or "").strip()
    if custom:
        paths.append(bpy.path.abspath(custom))
    paths.append(LOCAL_CONFIG_PATH)
    return paths


def load_shared_config(shared_config_path=""):
    for path in _get_config_paths(shared_config_path):
        try:
            if path and os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
    return {}


def save_shared_config(bot_token, chat_id, machine_name, shared_config_path=""):
    data = load_shared_config(shared_config_path)
    if bot_token:
        data["bot_token"] = bot_token
    if chat_id:
        data["chat_id"] = chat_id
    machine_names = data.get("machine_names", {})
    if machine_name:
        machine_names[HOSTNAME] = machine_name
    data["machine_names"] = machine_names

    for path in _get_config_paths(shared_config_path):
        try:
            folder = os.path.dirname(path)
            if folder and os.path.isdir(folder):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass


def play_alert_sound(sound_mode="CHIME_AND_SYSTEM"):
    """Plays a completion alert sound without blocking Blender's UI."""
    try:
        if sys.platform == "win32":
            import winsound

            if sound_mode in ("CHIME_AND_SYSTEM", "SYSTEM_ONLY"):
                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)

            if sound_mode == "CHIME_AND_SYSTEM":
                # Pleasant ascending chime (C5 - E5 - G5 - C6)
                notes = [(523, 140), (659, 140), (784, 140), (1046, 320)]
                for freq, dur in notes:
                    winsound.Beep(freq, dur)
            elif sound_mode == "ALARM_LONG":
                # Louder repeated alert for hearing from across the room
                for _ in range(3):
                    winsound.Beep(880, 220)
                    winsound.Beep(1175, 280)
                    time.sleep(0.15)
        elif sys.platform == "darwin":
            repeats = 3 if sound_mode == "ALARM_LONG" else 1
            for _ in range(repeats):
                subprocess.run(["afplay", "/System/Library/Sounds/Glass.aiff"], check=False)
        else:
            # Linux fallback: try paplay desktop bell, otherwise terminal bell
            try:
                subprocess.run(
                    ["paplay", "/usr/share/sounds/freedesktop/stereo/complete.oga"],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception:
                print("\a", end="", flush=True)
    except Exception as e:
        print(f"[Render Notifier] Could not play alert sound: {e}")


def send_telegram_message(bot_token, chat_id, text):
    """Sends a Telegram message using Python's standard library (zero external dependencies)."""
    if not bot_token or not chat_id:
        return False, "Missing Telegram Bot Token or Chat ID."

    url = f"https://api.telegram.org/bot{bot_token.strip()}/sendMessage"
    payload = json.dumps({
        "chat_id": chat_id.strip(),
        "text": text,
        "parse_mode": "HTML",
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp_data = json.loads(resp.read().decode("utf-8"))
            if resp_data.get("ok"):
                return True, "Telegram notification sent successfully."
            return False, f"Telegram API error: {resp_data}"
    except Exception as e:
        return False, f"Telegram connection error: {e}"


def dispatch_notifications_async(
    enable_sound,
    sound_mode,
    enable_telegram,
    bot_token,
    chat_id,
    message_text,
):
    def _worker():
        if enable_sound:
            play_alert_sound(sound_mode)
        if enable_telegram and bot_token and chat_id:
            _, msg = send_telegram_message(bot_token, chat_id, message_text)
            print(f"[Render Notifier] {msg}")

    t = threading.Thread(target=_worker, daemon=True)
    t.start()


def build_notification_config(prefs):
    shared_path = prefs.shared_config_path if prefs else ""
    shared = load_shared_config(shared_path)
    bot_token = (prefs.bot_token.strip() if prefs else "") or shared.get("bot_token", "")
    chat_id = (prefs.chat_id.strip() if prefs else "") or shared.get("chat_id", "")

    machine_name = prefs.machine_name.strip() if prefs else ""
    if not machine_name:
        machine_name = shared.get("machine_names", {}).get(HOSTNAME, HOSTNAME)

    enable_telegram = prefs.enable_telegram if prefs else True
    enable_sound = prefs.enable_sound if prefs else True
    sound_mode = prefs.sound_mode if prefs else "CHIME_AND_SYSTEM"
    notify_on_cancel = prefs.notify_on_cancel if prefs else False

    return {
        "bot_token": bot_token,
        "chat_id": chat_id,
        "machine_name": machine_name,
        "shared_config_path": shared_path,
        "enable_telegram": enable_telegram,
        "enable_sound": enable_sound,
        "sound_mode": sound_mode,
        "notify_on_cancel": notify_on_cancel,
    }


# =====================================================================
# PERSISTENT HANDLERS (Active across all .blend files)
# =====================================================================

@persistent
def on_render_init(scene, *args):
    _render_state["start_time"] = time.time()
    _render_state["frames_rendered"] = 0
    _render_state["is_rendering"] = True


@persistent
def on_render_post(scene, *args):
    _render_state["frames_rendered"] += 1


@persistent
def on_render_complete(scene, *args):
    if not _render_state["is_rendering"] and _render_state["start_time"] <= 0:
        elapsed = 0.0
    else:
        elapsed = time.time() - _render_state["start_time"]
    _render_state["is_rendering"] = False

    frames = max(1, _render_state["frames_rendered"])
    duration_str = format_duration(elapsed)
    avg_str = format_duration(elapsed / frames)

    filepath = bpy.data.filepath
    blend_name = os.path.basename(filepath) if filepath else "Untitled.blend"

    prefs = get_addon_prefs()
    cfg = build_notification_config(prefs)
    machine_name = cfg["machine_name"]
    now_str = datetime.now().strftime("%H:%M:%S")

    _render_state["last_summary"] = (
        f"Last render: {blend_name} | Time: {duration_str} ({frames} frame{'s' if frames != 1 else ''}) at {now_str}"
    )

    msg = (
        f"<b>Render Complete</b>\n\n"
        f"<b>Machine:</b> {machine_name}\n"
        f"<b>File:</b> <code>{blend_name}</code>\n"
        f"<b>Total Time:</b> <b>{duration_str}</b>\n"
        f"<b>Frames:</b> {frames} ({avg_str}/frame)\n"
        f"<b>Finished at:</b> {now_str}"
    )

    dispatch_notifications_async(
        enable_sound=cfg["enable_sound"],
        sound_mode=cfg["sound_mode"],
        enable_telegram=cfg["enable_telegram"],
        bot_token=cfg["bot_token"],
        chat_id=cfg["chat_id"],
        message_text=msg,
    )


@persistent
def on_render_cancel(scene, *args):
    if not _render_state["is_rendering"]:
        return
    elapsed = time.time() - _render_state["start_time"]
    _render_state["is_rendering"] = False

    prefs = get_addon_prefs()
    cfg = build_notification_config(prefs)
    if not cfg["notify_on_cancel"]:
        return

    filepath = bpy.data.filepath
    blend_name = os.path.basename(filepath) if filepath else "Untitled.blend"
    duration_str = format_duration(elapsed)
    frames = _render_state["frames_rendered"]
    now_str = datetime.now().strftime("%H:%M:%S")

    msg = (
        f"<b>Render Cancelled / Interrupted</b>\n\n"
        f"<b>Machine:</b> {cfg['machine_name']}\n"
        f"<b>File:</b> <code>{blend_name}</code>\n"
        f"<b>Elapsed Time:</b> {duration_str} ({frames} frames completed)\n"
        f"<b>Stopped at:</b> {now_str}"
    )

    dispatch_notifications_async(
        enable_sound=False,
        sound_mode=cfg["sound_mode"],
        enable_telegram=cfg["enable_telegram"],
        bot_token=cfg["bot_token"],
        chat_id=cfg["chat_id"],
        message_text=msg,
    )


# =====================================================================
# OPERATORS (Test Notification & Auto Chat ID Detection)
# =====================================================================

class RN_OT_DetectTelegramChatID(bpy.types.Operator):
    bl_idname = "render_notifier.detect_chat_id"
    bl_label = "Detect Chat ID Automatically"
    bl_description = "Send any message (e.g. 'Hi') to your Telegram bot first, then click this button to auto-fill your Chat ID"

    def execute(self, context):
        prefs = get_addon_prefs(context)
        if not prefs or not prefs.bot_token.strip():
            self.report({'ERROR'}, "Please paste your Telegram Bot Token above first.")
            return {'CANCELLED'}

        token = prefs.bot_token.strip()
        url = f"https://api.telegram.org/bot{token}/getUpdates"
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if not data.get("ok"):
                    self.report({'ERROR'}, f"Invalid Bot Token: {data}")
                    return {'CANCELLED'}

                results = data.get("result", [])
                if not results:
                    self.report(
                        {'WARNING'},
                        "No recent messages found. Open your bot in Telegram, send 'Hi', and click this button again.",
                    )
                    return {'CANCELLED'}

                # Read chat_id from the most recent update
                last_update = results[-1]
                msg_obj = (
                    last_update.get("message")
                    or last_update.get("edited_message")
                    or last_update.get("channel_post")
                    or {}
                )
                chat = msg_obj.get("chat", {})
                chat_id = str(chat.get("id", ""))
                user_name = chat.get("first_name") or chat.get("title") or chat.get("username") or "User"

                if not chat_id:
                    self.report({'WARNING'}, "Could not extract Chat ID. Send another message to your bot and retry.")
                    return {'CANCELLED'}

                prefs.chat_id = chat_id
                save_shared_config(
                    prefs.bot_token.strip(),
                    chat_id,
                    prefs.machine_name.strip(),
                    prefs.shared_config_path,
                )
                try:
                    bpy.ops.wm.save_userpref()
                except Exception:
                    pass

                self.report({'INFO'}, f"Chat ID detected ({chat_id} - {user_name}) and preferences saved!")
                return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, f"Failed to connect to Telegram: {e}")
            return {'CANCELLED'}


class RN_OT_TestRenderNotification(bpy.types.Operator):
    bl_idname = "render_notifier.test_notification"
    bl_label = "Test Notification & Sound"
    bl_description = "Plays the completion sound and sends a test message to your Telegram"

    def execute(self, context):
        prefs = get_addon_prefs(context)
        cfg = build_notification_config(prefs)

        if prefs:
            save_shared_config(
                cfg["bot_token"],
                cfg["chat_id"],
                cfg["machine_name"],
                cfg["shared_config_path"],
            )
            try:
                bpy.ops.wm.save_userpref()
            except Exception:
                pass

        filepath = bpy.data.filepath
        blend_name = os.path.basename(filepath) if filepath else "Test_Scene.blend"
        now_str = datetime.now().strftime("%H:%M:%S")

        if cfg["enable_sound"]:
            threading.Thread(target=play_alert_sound, args=(cfg["sound_mode"],), daemon=True).start()

        if cfg["enable_telegram"]:
            if not cfg["bot_token"] or not cfg["chat_id"]:
                self.report(
                    {'WARNING'},
                    "Sound played. For Telegram alerts, set your Bot Token and Chat ID in Add-on Preferences first.",
                )
                return {'FINISHED'}

            test_msg = (
                f"<b>Render Notifier Test</b>\n\n"
                f"<b>Machine:</b> {cfg['machine_name']}\n"
                f"<b>File:</b> <code>{blend_name}</code>\n"
                f"<b>Total Time:</b> <b>4m 15s</b> (Simulated)\n"
                f"<b>Finished at:</b> {now_str}\n\n"
                f"<i>Workstation alert configuration verified.</i>"
            )
            ok, msg = send_telegram_message(cfg["bot_token"], cfg["chat_id"], test_msg)
            if ok:
                self.report({'INFO'}, f"Test passed! Sound played and Telegram message sent ({cfg['machine_name']}).")
            else:
                self.report({'ERROR'}, msg)
                return {'CANCELLED'}
        else:
            self.report({'INFO'}, "Test sound played successfully.")

        return {'FINISHED'}


# =====================================================================
# ADD-ON PREFERENCES & RENDER PROPERTIES PANEL
# =====================================================================

def _on_prefs_updated(self, context):
    save_shared_config(
        self.bot_token.strip(),
        self.chat_id.strip(),
        self.machine_name.strip(),
        self.shared_config_path,
    )


class RenderNotifierPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__ if __package__ else __name__

    machine_name: StringProperty(
        name="Machine Name",
        description="Identifier shown in Telegram notifications for this workstation or render node",
        default=load_shared_config().get("machine_names", {}).get(HOSTNAME, HOSTNAME),
        update=_on_prefs_updated,
    )

    shared_config_path: StringProperty(
        name="Shared Config JSON (Optional)",
        description="Optional path to a JSON file on a synced/network folder to share Bot Token & machine names across multiple PCs",
        subtype='FILE_PATH',
        default="",
    )

    enable_telegram: BoolProperty(
        name="Send Telegram Notification",
        description="Sends a message to your Telegram account as soon as a render completes",
        default=True,
    )

    bot_token: StringProperty(
        name="Telegram Bot Token",
        description="Token from @BotFather on Telegram (e.g., 123456789:ABCdefGHIjklMNO...)",
        subtype='PASSWORD',
        default=load_shared_config().get("bot_token", ""),
        update=_on_prefs_updated,
    )

    chat_id: StringProperty(
        name="Telegram Chat ID",
        description="Your Telegram Chat ID (use the 'Detect Chat ID' button to auto-fill)",
        default=load_shared_config().get("chat_id", ""),
        update=_on_prefs_updated,
    )

    enable_sound: BoolProperty(
        name="Play Audio Alert",
        description="Plays a completion chime or alarm on this machine when a render finishes",
        default=True,
    )

    sound_mode: EnumProperty(
        name="Sound Mode",
        description="Choose the sound played when a render finishes",
        items=[
            ("CHIME_AND_SYSTEM", "Chime + System Sound (Recommended)", "Plays the system notification sound followed by a 4-note ascending chime"),
            ("ALARM_LONG", "Loud Alarm (3 Repeats)", "Ideal if you are away from your workstation and want a clear alert"),
            ("SYSTEM_ONLY", "System Sound Only", "Plays only the standard OS notification sound"),
        ],
        default="CHIME_AND_SYSTEM",
    )

    notify_on_cancel: BoolProperty(
        name="Notify on Render Cancel",
        description="Sends a Telegram notification if the render is interrupted or cancelled with ESC",
        default=False,
    )

    def draw(self, context):
        layout = self.layout

        box_id = layout.box()
        box_id.label(text="Workstation Identification", icon="DESKTOP")
        box_id.prop(self, "machine_name")
        box_id.prop(self, "shared_config_path")

        box_tg = layout.box()
        row_tg = box_tg.row()
        row_tg.prop(self, "enable_telegram", text="Telegram Notification (Mobile / Desktop)")
        if self.enable_telegram:
            col = box_tg.column(align=True)
            col.prop(self, "bot_token", text="Bot Token")
            row_chat = col.row(align=True)
            row_chat.prop(self, "chat_id", text="Chat ID")
            row_chat.operator("render_notifier.detect_chat_id", text="Detect Chat ID", icon="VIEWZOOM")

            help_box = box_tg.box()
            help_col = help_box.column(align=True)
            help_col.scale_y = 0.85
            help_col.label(text="How to get your Bot Token & Chat ID in 1 minute:", icon="INFO")
            help_col.label(text="1. On Telegram, open @BotFather, send /newbot, and copy your Bot Token.")
            help_col.label(text="2. Paste the Token above, open your new bot in Telegram, and send 'Hi'.")
            help_col.label(text="3. Click 'Detect Chat ID' above and you are ready to go.")

        box_snd = layout.box()
        box_snd.prop(self, "enable_sound", text="Audio Alert on Finish")
        if self.enable_sound:
            box_snd.prop(self, "sound_mode", text="Sound")

        box_extra = layout.box()
        box_extra.prop(self, "notify_on_cancel")

        layout.separator()
        row_test = layout.row()
        row_test.scale_y = 1.5
        row_test.operator("render_notifier.test_notification", icon="PLAY")


class RN_PT_RenderNotifierPanel(bpy.types.Panel):
    bl_label = "Render Notifier"
    bl_idname = "RN_PT_render_notifier_panel"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "render"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        prefs = get_addon_prefs(context)
        if not prefs:
            layout.label(text="Configure add-on in Edit > Preferences > Add-ons", icon="ERROR")
            return

        col = layout.column(align=True)
        col.prop(prefs, "machine_name", text="Machine")
        row = col.row(align=True)
        row.prop(prefs, "enable_telegram", text="Telegram", toggle=True)
        row.prop(prefs, "enable_sound", text="Sound Alert", toggle=True)

        layout.separator()
        layout.label(text=_render_state["last_summary"], icon="TIME")
        layout.operator("render_notifier.test_notification", text="Test Alert Now", icon="PLAY")


CLASSES = (
    RN_OT_DetectTelegramChatID,
    RN_OT_TestRenderNotification,
    RenderNotifierPreferences,
    RN_PT_RenderNotifierPanel,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)

    if on_render_init not in bpy.app.handlers.render_init:
        bpy.app.handlers.render_init.append(on_render_init)
    if on_render_post not in bpy.app.handlers.render_post:
        bpy.app.handlers.render_post.append(on_render_post)
    if on_render_complete not in bpy.app.handlers.render_complete:
        bpy.app.handlers.render_complete.append(on_render_complete)
    if on_render_cancel not in bpy.app.handlers.render_cancel:
        bpy.app.handlers.render_cancel.append(on_render_cancel)


def unregister():
    if on_render_init in bpy.app.handlers.render_init:
        bpy.app.handlers.render_init.remove(on_render_init)
    if on_render_post in bpy.app.handlers.render_post:
        bpy.app.handlers.render_post.remove(on_render_post)
    if on_render_complete in bpy.app.handlers.render_complete:
        bpy.app.handlers.render_complete.remove(on_render_complete)
    if on_render_cancel in bpy.app.handlers.render_cancel:
        bpy.app.handlers.render_cancel.remove(on_render_cancel)

    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
