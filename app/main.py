import os
import sys
import shutil
from datetime import date, datetime
from pathlib import Path
from typing import Optional, List

from fastapi import FastAPI, Request, Depends, HTTPException, Form, UploadFile, File, status
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from . import models, schemas, crud
from .database import engine, get_db, DB_PATH, Base

# 初始化資料表
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="診所內部管理系統",
    description="慢箋領藥提醒、診所儀表板與內部輔助工具",
    version="1.0.0"
)

# 掛載靜態檔案與模板 (相容 PyInstaller 打包路徑)
if getattr(sys, 'frozen', False):
    APP_DIR = Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent)) / "app"
else:
    APP_DIR = Path(__file__).resolve().parent

STATIC_DIR = APP_DIR / "static"
TEMPLATE_DIR = APP_DIR / "templates"

STATIC_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))


@app.on_event("startup")
def on_startup():
    """應用程式啟動時，初始化預設設定值"""
    db = next(get_db())
    try:
        crud.init_default_presets(db)
    finally:
        db.close()


# 取得本機區網 IP
def get_local_ip() -> str:
    try:
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


# ==========================================
# 頁面路由 (HTML Pages)
# ==========================================

@app.get("/", response_class=HTMLResponse)
def index_page(request: Request, db: Session = Depends(get_db)):
    """診所入口首頁 / Dashboard"""
    stats = crud.get_dashboard_stats(db)
    drug_presets = crud.get_presets(db, "drug")
    status_presets = crud.get_presets(db, "status")
    local_ip = get_local_ip()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "page_title": "診所儀表板",
            "stats": stats,
            "drug_presets": drug_presets,
            "status_presets": status_presets,
            "active_nav": "home",
            "local_ip": local_ip
        }
    )


@app.get("/prescriptions", response_class=HTMLResponse)
def prescriptions_page(request: Request, db: Session = Depends(get_db)):
    """慢箋領藥提醒管理主頁面"""
    drug_presets = crud.get_presets(db, "drug")
    status_presets = crud.get_presets(db, "status")
    local_ip = get_local_ip()
    return templates.TemplateResponse(
        request=request,
        name="prescriptions.html",
        context={
            "page_title": "慢箋領藥提醒",
            "drug_presets": drug_presets,
            "status_presets": status_presets,
            "today": date.today().isoformat(),
            "active_nav": "prescriptions",
            "local_ip": local_ip
        }
    )


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, db: Session = Depends(get_db)):
    """設定與資料庫備份頁面"""
    drug_presets = crud.get_presets(db, "drug")
    status_presets = crud.get_presets(db, "status")
    local_ip = get_local_ip()
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={
            "page_title": "系統設定與備份",
            "drug_presets": drug_presets,
            "status_presets": status_presets,
            "active_nav": "settings",
            "local_ip": local_ip
        }
    )


# ==========================================
# 慢箋與領藥 API (REST API)
# ==========================================

@app.get("/api/prescriptions", response_model=List[schemas.PrescriptionOut])
def api_get_prescriptions(
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """取得所有慢箋清單 (供 Alpine.js 響應式表格)"""
    items = crud.get_prescriptions(db, search=search, status_filter=status_filter)
    return items


@app.get("/api/prescriptions/{prescription_id}", response_model=schemas.PrescriptionOut)
def api_get_prescription(prescription_id: int, db: Session = Depends(get_db)):
    item = crud.get_prescription(db, prescription_id)
    if not item:
        raise HTTPException(status_code=404, detail="找不到該慢箋記錄")
    return item


@app.post("/api/prescriptions", response_model=schemas.PrescriptionOut)
def api_create_prescription(data: schemas.PrescriptionCreate, db: Session = Depends(get_db)):
    return crud.create_prescription(db, data)


@app.put("/api/prescriptions/{prescription_id}", response_model=schemas.PrescriptionOut)
def api_update_prescription(
    prescription_id: int,
    data: schemas.PrescriptionUpdate,
    db: Session = Depends(get_db)
):
    item = crud.update_prescription(db, prescription_id, data)
    if not item:
        raise HTTPException(status_code=404, detail="找不到該慢箋記錄")
    return item


@app.delete("/api/prescriptions/{prescription_id}")
def api_delete_prescription(prescription_id: int, db: Session = Depends(get_db)):
    success = crud.delete_prescription(db, prescription_id)
    if not success:
        raise HTTPException(status_code=404, detail="找不到該慢箋記錄")
    return {"status": "success", "message": "已刪除慢箋記錄"}


@app.post("/api/prescriptions/{prescription_id}/refill", response_model=schemas.PrescriptionOut)
def api_refill_prescription(
    prescription_id: int,
    req: schemas.RefillActionRequest,
    db: Session = Depends(get_db)
):
    """
    一鍵完成領藥並自動展延下一次提醒：
    寫入領藥歷史、計算下次提醒日期、重設狀態為空白
    """
    item = crud.complete_refill(db, prescription_id, req)
    if not item:
        raise HTTPException(status_code=404, detail="找不到該慢箋記錄")
    return item


@app.post("/api/prescriptions/{prescription_id}/quick-status")
def api_quick_update_status(
    prescription_id: int,
    new_status: str = Form(...),
    db: Session = Depends(get_db)
):
    """快速修改慢箋狀態 (例如：一鍵標為已聯絡或空白)"""
    item = crud.update_prescription(
        db, prescription_id, schemas.PrescriptionUpdate(status=new_status)
    )
    if not item:
        raise HTTPException(status_code=404, detail="找不到該慢箋記錄")
    return {"status": "success", "new_status": item.status}


# ==========================================
# 領藥歷史 API
# ==========================================

@app.get("/api/prescriptions/{prescription_id}/histories", response_model=List[schemas.DispenseHistoryOut])
def api_get_histories(prescription_id: int, db: Session = Depends(get_db)):
    item = crud.get_prescription(db, prescription_id)
    if not item:
        raise HTTPException(status_code=404, detail="找不到該慢箋記錄")
    return item.histories


@app.post("/api/prescriptions/{prescription_id}/histories", response_model=schemas.DispenseHistoryOut)
def api_add_history(
    prescription_id: int,
    data: schemas.DispenseHistoryCreate,
    db: Session = Depends(get_db)
):
    history = crud.add_dispense_history(db, prescription_id, data)
    if not history:
        raise HTTPException(status_code=404, detail="找不到該慢箋記錄")
    return history


@app.delete("/api/histories/{history_id}")
def api_delete_history(history_id: int, db: Session = Depends(get_db)):
    success = crud.delete_dispense_history(db, history_id)
    if not success:
        raise HTTPException(status_code=404, detail="找不到該歷史記錄")
    return {"status": "success", "message": "已刪除領藥歷史"}


# ==========================================
# 快捷庫設定 API (Preset API)
# ==========================================

@app.get("/api/presets", response_model=List[schemas.PresetItemOut])
def api_get_presets(category: str, db: Session = Depends(get_db)):
    return crud.get_presets(db, category)


@app.post("/api/presets", response_model=schemas.PresetItemOut)
def api_create_preset(data: schemas.PresetItemCreate, db: Session = Depends(get_db)):
    return crud.create_preset(db, data)


@app.delete("/api/presets/{preset_id}")
def api_delete_preset(preset_id: int, db: Session = Depends(get_db)):
    success = crud.delete_preset(db, preset_id)
    if not success:
        raise HTTPException(status_code=404, detail="找不到該快捷項目")
    return {"status": "success", "message": "已刪除快捷項目"}


# ==========================================
# 資料庫備份與還原
# ==========================================

@app.get("/api/backup/download")
def api_download_backup():
    """下載 clinic.db 單檔備份"""
    if not DB_PATH.exists():
        raise HTTPException(status_code=404, detail="資料庫檔案尚未建立")
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"clinic_backup_{timestamp}.db"
    return FileResponse(
        path=str(DB_PATH),
        filename=filename,
        media_type="application/octet-stream"
    )


@app.post("/api/backup/restore")
async def api_restore_backup(file: UploadFile = File(...)):
    """還原 clinic.db 備份檔案"""
    if not file.filename.endswith(".db"):
        raise HTTPException(status_code=400, detail="請上傳 .db 格式的資料庫備份檔")
    
    try:
        # 先做一個當前暫存備份以防萬一
        temp_backup = DB_PATH.with_suffix(".db.bak")
        if DB_PATH.exists():
            shutil.copyfile(DB_PATH, temp_backup)
        
        # 覆寫資料庫
        with open(DB_PATH, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        return JSONResponse({
            "status": "success",
            "message": "資料庫還原成功！請重新整理頁面以讀取新資料。"
        })
    except Exception as e:
        # 若失敗則恢復暫存備份
        if temp_backup.exists():
            shutil.copyfile(temp_backup, DB_PATH)
        raise HTTPException(status_code=500, detail=f"還原失敗: {str(e)}")
