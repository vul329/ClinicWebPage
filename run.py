import os
import sys
import socket
import threading
import time
import webbrowser
import winreg
import traceback
from pathlib import Path

# 確保路徑設定正確
if getattr(sys, 'frozen', False):
    current_dir = Path(sys.executable).resolve().parent
else:
    current_dir = Path(__file__).resolve().parent

os.chdir(current_dir)
sys.path.insert(0, str(current_dir))

LOG_FILE = current_dir / "clinic_startup.log"

def log_debug(msg: str):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass

log_debug("--- Starting Clinic Management System ---")

# =========================================================================
# 關鍵修正：Windows --noconsole 模式下 sys.stdout/stderr 為 None，
# 需重導向至虛擬串流以防止 uvicorn logging formatter (isatty) 崩潰
# =========================================================================
class NullStream:
    def write(self, text):
        pass
    def flush(self):
        pass
    def isatty(self):
        return False

if sys.stdout is None:
    sys.stdout = NullStream()
if sys.stderr is None:
    sys.stderr = NullStream()
if sys.stdin is None:
    sys.stdin = NullStream()

try:
    from PIL import Image, ImageDraw
    import pystray
    from pystray import MenuItem as item, Menu
    import uvicorn
    from app.main import app
    log_debug("Modules imported successfully.")
except Exception as e:
    log_debug(f"Module import error: {traceback.format_exc()}")

REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
REG_KEY_NAME = "ClinicManagementSystemHost"


def get_local_ip() -> str:
    """取得主機的區網 IP 地址"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def is_port_in_use(port: int = 8000) -> bool:
    """檢查 8000 埠是否已被佔用"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0


def is_autostart_enabled() -> bool:
    """檢查是否已啟用 Windows 開機自動啟動"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, REG_KEY_NAME)
            return bool(val)
    except Exception:
        return False


def toggle_autostart(icon, item):
    """切換開機自動啟動狀態 (寫入 / 刪除 Windows 機碼)"""
    current_state = is_autostart_enabled()
    new_state = not current_state
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if new_state:
                if getattr(sys, 'frozen', False):
                    exe_path = f'"{sys.executable}"'
                else:
                    exe_path = f'"{sys.executable}" "{Path(__file__).resolve()}"'
                winreg.SetValueEx(key, REG_KEY_NAME, 0, winreg.REG_SZ, exe_path)
                if icon:
                    icon.notify("已設定為「開機自動啟動」！", "診所管理系統")
            else:
                try:
                    winreg.DeleteValue(key, REG_KEY_NAME)
                except FileNotFoundError:
                    pass
                if icon:
                    icon.notify("已取消「開機自動啟動」！", "診所管理系統")
    except Exception as e:
        if icon:
            icon.notify(f"設定失敗: {e}", "診所管理系統")


def ensure_firewall_rule():
    """自動為 8000 埠建立 Windows 防火牆允許規則 (允許其他診間電腦連線)"""
    try:
        import subprocess
        chk = subprocess.run(
            'netsh advfirewall firewall show rule name="診所管理系統 (8000)"',
            shell=True, capture_output=True, text=True
        )
        if "診所管理系統" not in chk.stdout:
            subprocess.run(
                'netsh advfirewall firewall add rule name="診所管理系統 (8000)" dir=in action=allow protocol=TCP localport=8000 profile=private,domain',
                shell=True, capture_output=True
            )
            log_debug("Firewall rule added.")
    except Exception as e:
        log_debug(f"Firewall rule error: {e}")


def create_tray_icon_image():
    """使用 Pillow 繪製診所十字圖示 (綠底白十字)"""
    size = 64
    image = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    
    # 圓角綠色背景
    draw.rounded_rectangle([2, 2, size - 3, size - 3], radius=14, fill=(13, 148, 136, 255))
    
    # 白色十字
    cross_color = (255, 255, 255, 255)
    draw.rectangle([25, 12, 39, 52], fill=cross_color)  # 直槓
    draw.rectangle([12, 25, 52, 39], fill=cross_color)  # 橫槓
    
    return image


class ServerThread(threading.Thread):
    """在獨立背景執行緒中運行 Uvicorn 伺服器"""
    def __init__(self):
        super().__init__(daemon=True)
        self.server = None

    def run(self):
        try:
            log_debug("Starting uvicorn server in ServerThread on 0.0.0.0:8000...")
            config = uvicorn.Config(
                app=app,
                host="0.0.0.0",
                port=8000,
                log_config=None,
                access_log=False
            )
            self.server = uvicorn.Server(config)
            self.server.run()
            log_debug("Uvicorn server stopped.")
        except Exception as e:
            log_debug(f"Uvicorn ServerThread Exception: {traceback.format_exc()}")

    def stop(self):
        if self.server:
            self.server.should_exit = True


server_thread = ServerThread()


def open_browser(icon=None, item=None):
    """開啟本機瀏覽器"""
    webbrowser.open("http://127.0.0.1:8000")


def copy_lan_url(icon=None, item=None):
    """複製區網連線網址到剪貼簿"""
    ip = get_local_ip()
    url = f"http://{ip}:8000"
    try:
        import pyperclip
        pyperclip.copy(url)
        if icon:
            icon.notify(f"已複製連線網址：{url}\n可傳送給醫師/護理師直接貼上瀏覽器使用！", "診所管理系統")
    except Exception:
        if icon:
            icon.notify(f"連線網址：{url}", "診所管理系統")


def exit_action(icon, item):
    """關閉系統並結束背景伺服器"""
    log_debug("Exiting application...")
    if icon:
        icon.stop()
    server_thread.stop()
    sys.exit(0)


if __name__ == "__main__":
    try:
        local_ip = get_local_ip()
        log_debug(f"Detected local IP: {local_ip}")

        # 若 8000 埠已在執行，直接開啟網頁並退出
        if is_port_in_use(8000):
            log_debug("Port 8000 is in use, opening browser and exiting.")
            webbrowser.open("http://127.0.0.1:8000")
            sys.exit(0)

        # 嘗試設定防火牆允許區網入站
        ensure_firewall_rule()

        # 1. 啟動背景伺服器 (0.0.0.0)
        server_thread.start()
        log_debug("ServerThread started.")

        # 2. 自動延遲開啟本機瀏覽器
        threading.Thread(target=lambda: (time.sleep(1.5), open_browser()), daemon=True).start()

        # 3. 建立常駐右下角系統匣圖示
        icon_image = create_tray_icon_image()

        menu = Menu(
            item(f"🩺 星澤診所管理系統 (主機運行中)", None, enabled=False),
            item(f"📡 區網連線 IP: {local_ip}", None, enabled=False),
            Menu.SEPARATOR,
            item("🌐 開啟系統網頁", open_browser, default=True),
            item("📋 複製其他電腦連線網址", copy_lan_url),
            Menu.SEPARATOR,
            item("⚙️ 開機自動啟動", toggle_autostart, checked=lambda item: is_autostart_enabled()),
            Menu.SEPARATOR,
            item("❌ 結束系統", exit_action)
        )

        tray_icon = pystray.Icon(
            name="ClinicApp",
            icon=icon_image,
            title=f"星澤診所管理系統 (連線網址: http://{local_ip}:8000)",
            menu=menu
        )

        log_debug("Running pystray tray icon loop...")
        tray_icon.run()
        log_debug("Pystray tray icon loop ended.")

    except Exception as e:
        log_debug(f"Main Exception: {traceback.format_exc()}")
