import os
import sys
import shutil
from datetime import date, datetime
from pathlib import Path
from typing import Optional, List

from fastapi import FastAPI, Request, Depends, HTTPException, Form, UploadFile, File, status
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse, RedirectResponse, Response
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

# 衛教資料庫圖片上傳目錄 (保存在專案根目錄/uploads/education)
if getattr(sys, 'frozen', False):
    UPLOAD_BASE_DIR = Path(sys.executable).resolve().parent / "uploads"
else:
    UPLOAD_BASE_DIR = Path(__file__).resolve().parent.parent / "uploads"

UPLOAD_EDUCATION_DIR = UPLOAD_BASE_DIR / "education"
UPLOAD_EDUCATION_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_BASE_DIR)), name="uploads")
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


@app.get("/education", response_class=HTMLResponse)
def education_page(request: Request, db: Session = Depends(get_db)):
    """衛教資料庫主頁面"""
    tags = crud.get_all_education_tags(db)
    local_ip = get_local_ip()
    return templates.TemplateResponse(
        request=request,
        name="education.html",
        context={
            "page_title": "衛教資料庫",
            "tags": tags,
            "local_ip": local_ip,
            "active_nav": "education"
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
# 衛教資料庫 API (Education Article APIs)
# ==========================================

@app.get("/api/education/articles", response_model=List[schemas.EducationArticleOut])
def api_get_education_articles(
    search: Optional[str] = None,
    tag: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """取得衛教文章清單"""
    return crud.get_education_articles(db, search=search, tag=tag)


@app.get("/api/education/articles/{article_id}", response_model=schemas.EducationArticleOut)
def api_get_education_article(article_id: int, db: Session = Depends(get_db)):
    item = crud.get_education_article(db, article_id)
    if not item:
        raise HTTPException(status_code=404, detail="找不到該衛教文章")
    return item


@app.post("/api/education/articles", response_model=schemas.EducationArticleOut)
def api_create_education_article(
    data: schemas.EducationArticleCreate,
    db: Session = Depends(get_db)
):
    return crud.create_education_article(db, data)


@app.put("/api/education/articles/{article_id}", response_model=schemas.EducationArticleOut)
def api_update_education_article(
    article_id: int,
    data: schemas.EducationArticleUpdate,
    db: Session = Depends(get_db)
):
    item = crud.update_education_article(db, article_id, data)
    if not item:
        raise HTTPException(status_code=404, detail="找不到該衛教文章")
    return item


@app.delete("/api/education/articles/{article_id}")
def api_delete_education_article(article_id: int, db: Session = Depends(get_db)):
    success = crud.delete_education_article(db, article_id)
    if not success:
        raise HTTPException(status_code=404, detail="找不到該衛教文章")
    return {"status": "success", "message": "已刪除衛教文章"}


@app.post("/api/education/articles/{article_id}/toggle-pin", response_model=schemas.EducationArticleOut)
def api_toggle_pin_article(article_id: int, db: Session = Depends(get_db)):
    item = crud.toggle_pin_article(db, article_id)
    if not item:
        raise HTTPException(status_code=404, detail="找不到該衛教文章")
    return item


@app.post("/api/education/articles/reorder")
def api_reorder_articles(
    req: schemas.ReorderArticlesRequest,
    db: Session = Depends(get_db)
):
    """接收拖曳後的新 ID 排序陣列並更新資料庫"""
    crud.reorder_articles(db, req.ordered_ids)
    return {"status": "success", "message": "排序更新成功"}


@app.get("/api/education/tags", response_model=List[str])
def api_get_education_tags(db: Session = Depends(get_db)):
    return crud.get_all_education_tags(db)


@app.post("/api/education/upload-image")
async def api_upload_education_image(file: UploadFile = File(...)):
    """衛教圖片上傳處理：儲存至 uploads/education/，自動壓縮大圖"""
    try:
        from PIL import Image
        import uuid

        # 產生唯一檔名
        ext = Path(file.filename).suffix.lower()
        if ext not in [".jpg", ".jpeg", ".png", ".webp", ".gif"]:
            ext = ".png"

        unique_name = f"edu_{uuid.uuid4().hex[:12]}{ext}"
        file_path = UPLOAD_EDUCATION_DIR / unique_name

        # 使用 PIL 開啟並限制最大寬度 1600px 進行適度壓縮以加快載入
        image = Image.open(file.file)
        max_size = 1600
        if image.width > max_size or image.height > max_size:
            image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        
        # 儲存圖片
        if ext in [".jpg", ".jpeg"]:
            if image.mode in ("RGBA", "P"):
                image = image.convert("RGB")
            image.save(file_path, quality=85, optimize=True)
        else:
            image.save(file_path, optimize=True)

        return {"url": f"/uploads/education/{unique_name}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"圖片上傳失敗: {str(e)}")


# ==========================================
# 資料庫備份與還原 (全系統 & 衛教專屬)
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
        temp_backup = DB_PATH.with_suffix(".db.bak")
        if DB_PATH.exists():
            shutil.copyfile(DB_PATH, temp_backup)
        
        with open(DB_PATH, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        return JSONResponse({
            "status": "success",
            "message": "資料庫已成功還原！請重新整理網頁檢視最新資料。"
        })
    except Exception as e:
        if temp_backup.exists():
            shutil.copyfile(temp_backup, DB_PATH)
        raise HTTPException(status_code=500, detail=f"資料庫還原失敗: {str(e)}")


@app.get("/api/backup/download-full-zip")
def api_download_full_zip():
    """全系統完整打包備份 (clinic.db + uploads 圖片目錄)"""
    import zipfile

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = f"clinic_full_backup_{timestamp}.zip"
    temp_zip_path = UPLOAD_BASE_DIR.parent / f"temp_{zip_filename}"
    
    try:
        with zipfile.ZipFile(temp_zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            if DB_PATH.exists():
                zf.write(DB_PATH, arcname="clinic.db")
            
            if UPLOAD_EDUCATION_DIR.exists():
                for img_file in UPLOAD_EDUCATION_DIR.glob("*.*"):
                    zf.write(img_file, arcname=f"uploads/education/{img_file.name}")

        return FileResponse(
            path=str(temp_zip_path),
            filename=zip_filename,
            media_type="application/zip"
        )
    except Exception as e:
        if temp_zip_path.exists():
            temp_zip_path.unlink()
        raise HTTPException(status_code=500, detail=f"建立全系統備份包失敗: {str(e)}")


@app.post("/api/backup/restore-full-zip")
async def api_restore_full_zip(file: UploadFile = File(...)):
    """還原全系統完整打包備份 (.zip)"""
    import zipfile

    if not file.filename.endswith(".zip"):
        raise HTTPException(status_code=400, detail="請上傳 .zip 格式的完整備份包")

    try:
        temp_zip = UPLOAD_BASE_DIR.parent / "temp_restore.zip"
        with open(temp_zip, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        with zipfile.ZipFile(temp_zip, "r") as zf:
            # 還原 clinic.db
            if "clinic.db" in zf.namelist():
                if DB_PATH.exists():
                    shutil.copyfile(DB_PATH, DB_PATH.with_suffix(".db.bak"))
                zf.extract("clinic.db", path=str(DB_PATH.parent))

            # 還原 uploads/education/ 圖片
            for name in zf.namelist():
                if name.startswith("uploads/education/") and not name.endswith("/"):
                    filename = Path(name).name
                    with zf.open(name) as src, open(UPLOAD_EDUCATION_DIR / filename, "wb") as dst:
                        shutil.copyfileobj(src, dst)

        if temp_zip.exists():
            temp_zip.unlink()

        return {"status": "success", "message": "全系統備份包（資料庫與圖片）已成功還原！"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"還原完整備份包失敗: {str(e)}")


# 衛教專用：匯出 JSON
@app.get("/api/education/backup/export-json")
def api_export_education_json(db: Session = Depends(get_db)):
    """匯出衛教文章庫為 JSON 檔案"""
    import json
    articles = crud.get_education_articles(db)
    data = []
    for a in articles:
        data.append({
            "title": a.title,
            "content": a.content,
            "tags": a.tags,
            "is_pinned": a.is_pinned,
            "sort_order": a.sort_order
        })

    content = json.dumps(data, ensure_ascii=False, indent=2)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"education_articles_{timestamp}.json"
    
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# 衛教專用：匯入 JSON
@app.post("/api/education/backup/import-json")
async def api_import_education_json(
    file: UploadFile = File(...),
    mode: str = Form("merge"),  # "merge" 或 "overwrite"
    db: Session = Depends(get_db)
):
    """匯入衛教文章 JSON 檔案"""
    import json
    try:
        content = await file.read()
        items = json.loads(content.decode("utf-8"))
        if not isinstance(items, list):
            raise ValueError("JSON 格式需為文章陣列")

        if mode == "overwrite":
            db.query(models.EducationArticle).delete()
            db.commit()

        imported_count = 0
        for item in items:
            if "title" in item and "content" in item:
                art = models.EducationArticle(
                    title=item.get("title", "").strip(),
                    content=item.get("content", ""),
                    tags=item.get("tags", ""),
                    is_pinned=item.get("is_pinned", False),
                    sort_order=item.get("sort_order", 0)
                )
                db.add(art)
                imported_count += 1

        db.commit()
        return {
            "status": "success",
            "message": f"成功匯入 {imported_count} 篇衛教文章！",
            "count": imported_count
        }
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"JSON 匯入失敗: {str(e)}")


# 衛教專用：下載圖片壓縮包
@app.get("/api/education/backup/download-images-zip")
def api_download_education_images_zip():
    """下載衛教圖片庫 ZIP 壓縮檔"""
    import zipfile
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = f"education_images_{timestamp}.zip"
    temp_zip = UPLOAD_BASE_DIR.parent / f"temp_{zip_filename}"
    
    try:
        with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            if UPLOAD_EDUCATION_DIR.exists():
                for img_file in UPLOAD_EDUCATION_DIR.glob("*.*"):
                    zf.write(img_file, arcname=img_file.name)

        return FileResponse(
            path=str(temp_zip),
            filename=zip_filename,
            media_type="application/zip"
        )
    except Exception as e:
        if temp_zip.exists():
            temp_zip.unlink()
        raise HTTPException(status_code=500, detail=f"壓縮衛教圖片失敗: {str(e)}")


# 衛教專用：還原圖片壓縮包
@app.post("/api/education/backup/restore-images-zip")
async def api_restore_education_images_zip(file: UploadFile = File(...)):
    """上傳還原衛教圖片庫 ZIP 壓縮檔"""
    import zipfile
    if not file.filename.endswith(".zip"):
        raise HTTPException(status_code=400, detail="請上傳 .zip 格式的圖片壓縮檔")

    try:
        temp_zip = UPLOAD_BASE_DIR.parent / "temp_restore_imgs.zip"
        with open(temp_zip, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        with zipfile.ZipFile(temp_zip, "r") as zf:
            zf.extractall(path=str(UPLOAD_EDUCATION_DIR))

        if temp_zip.exists():
            temp_zip.unlink()

        return {"status": "success", "message": "衛教圖片庫已成功還原！"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"圖片庫還原失敗: {str(e)}")

