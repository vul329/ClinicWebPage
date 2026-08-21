import os
import sys
import socket
import threading
import time
import webbrowser
import winreg
from pathlib import Path
from PIL import Image, ImageDraw
import pystray
from pystray import MenuItem as item, Menu

# 確保路徑設定正確
if getattr(sys, 'frozen', False):
    current_dir = Path(sys.executable).resolve().parent
else:
    current_dir = Path(__file__).resolve().parent

os.chdir(current_dir)
sys.path.insert(0, str(current_dir))

from app.main import app
import uvicorn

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


def create_tray_icon_image():
    """使用 Pillow 動態繪製醫療十字圖示 (綠底白十字)"""
    size = 64
    image = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    
    # 圓角綠色背景
    draw.rounded_rectangle([2, 2, size - 3, size - 3], radius=14, fill=(13, 148, 136, 255))
    
    # 白色十字
    cross_color = (255, 255, 255, 255)
    # 直槓
    draw.rectangle([25, 12, 39, 52], fill=cross_color)
    # 橫槓
    draw.rectangle([12, 25, 52, 39], fill=cross_color)
    
    return image


class ServerThread(threading.Thread):
    """在獨立背景執行緒中運行 Uvicorn 伺服器"""
    def __init__(self):
        super().__init__(daemon=True)
        self.server = None

    def run(self):
        # 監聽 0.0.0.0 支援診所全區網連線
        config = uvicorn.Config(app=app, host="0.0.0.0", port=8000, log_level="warning")
        self.server = uvicorn.Server(config)
        self.server.run()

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
    if icon:
        icon.stop()
    server_thread.stop()
    sys.exit(0)


if __name__ == "__main__":
    local_ip = get_local_ip()

    # 若 8000 埠已在執行，直接開啟網頁並退出，避免重複啟動
    if is_port_in_use(8000):
        webbrowser.open("http://127.0.0.1:8000")
        sys.exit(0)

    # 1. 啟動背景伺服器 (支援 0.0.0.0 區網)
    server_thread.start()

    # 2. 自動延遲開啟本機瀏覽器
    threading.Thread(target=lambda: (time.sleep(1.2), open_browser()), daemon=True).start()

    # 3. 建立常駐右下角系統匣圖示 (System Tray)
    icon_image = create_tray_icon_image()

    menu = Menu(
        item(f"🩺 診所管理系統 (主機運行中)", None, enabled=False),
        item(f"📡 區網連線 IP: {local_ip}", None, enabled=False),
        Menu.SEPARATOR,
        item("🌐 開啟系統網頁", open_browser, default=True),
        item("📋 複製其他電腦連線網址", copy_lan_url),
        Menu.SEPARATOR,
        item("⚙️ 開機自動啟動", toggle_autostart, checked=lambda item: is_autostart_enabled()),
        Menu.SEPARATOR,
        item("❌ 結束診所系統", exit_action)
    )

    tray_icon = pystray.Icon(
        name="ClinicApp",
        icon=icon_image,
        title=f"診所內部管理系統 (主機連線網址: http://{local_ip}:8000)",
        menu=menu
    )

    # 進入圖示事件迴圈 (阻塞直到點選結束)
    tray_icon.run()
