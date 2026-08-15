import os
import sys
import socket
import threading
import time
import webbrowser
from pathlib import Path

# 切換到當前檔案所在目錄
if getattr(sys, 'frozen', False):
    current_dir = Path(sys.executable).resolve().parent
else:
    current_dir = Path(__file__).resolve().parent

os.chdir(current_dir)
sys.path.insert(0, str(current_dir))

# 直接匯入 app 物件，避免 PyInstaller 打包時 uvicorn 字串動態匯入失敗
from app.main import app
import uvicorn

def is_port_in_use(port: int = 8000) -> bool:
    """檢查指定 Port 是否已被佔用"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0

def open_browser():
    time.sleep(1.0)
    print("\n[瀏覽器] 正在自動開啟系統頁面: http://127.0.0.1:8000\n")
    webbrowser.open("http://127.0.0.1:8000")

if __name__ == "__main__":
    print("=" * 55)
    print("        診所內部管理系統 (Clinic System)")
    print("=" * 55)

    if is_port_in_use(8000):
        print("系統已經在背景運行中！正在為您開啟瀏覽器...")
        webbrowser.open("http://127.0.0.1:8000")
        print("\n提示: 系統網址為 http://127.0.0.1:8000")
        print("=" * 55)
        time.sleep(2)
        sys.exit(0)

    print("正在啟動本地伺服器...")
    print("系統網址: http://127.0.0.1:8000")
    print("提示: 請保持此視窗開啟，關閉視窗即停止系統運行。")
    print("=" * 55)

    threading.Thread(target=open_browser, daemon=True).start()
    
    try:
        # 直接傳入 app 實例
        uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
    except Exception as e:
        print(f"\n[錯誤] 系統執行時發生異常: {e}")
        input("\n請按 Enter 鍵結束...")
