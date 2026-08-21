from datetime import date, datetime, timedelta
from typing import List, Optional
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_, desc, asc

from . import models, schemas

DEFAULT_DRUGS = [
    "xyz+ava",
    "sleep pill",
    "htn",
    "DM",
    "hyperlipidemia"
]

DEFAULT_STATUSES = [
    "空白",
    "已聯絡病患",
    "持續跳通知"
]

def init_default_presets(db: Session):
    """初始化系統預設藥名與狀態快捷庫"""
    # 檢查藥品
    existing_drugs = db.query(models.PresetItem).filter_by(category="drug").count()
    if existing_drugs == 0:
        for idx, drug in enumerate(DEFAULT_DRUGS):
            db.add(models.PresetItem(
                category="drug",
                name=drug,
                sort_order=idx + 1,
                is_system=True
            ))
    
    # 檢查狀態
    existing_statuses = db.query(models.PresetItem).filter_by(category="status").count()
    if existing_statuses == 0:
        for idx, st in enumerate(DEFAULT_STATUSES):
            db.add(models.PresetItem(
                category="status",
                name=st,
                sort_order=idx + 1,
                is_system=True
            ))
    db.commit()


def check_and_update_due_statuses(db: Session):
    """
    檢查所有慢箋：
    若今日 >= 提醒日，且狀態非「已聯絡病患」，
    自動轉為「持續跳通知」
    """
    today = date.today()
    # 找出已經到期且狀態不是「已聯絡病患」的慢箋
    due_items = db.query(models.Prescription).filter(
        models.Prescription.reminder_date <= today,
        models.Prescription.status != "已聯絡病患"
    ).all()

    updated = False
    for item in due_items:
        if item.status != "持續跳通知":
            item.status = "持續跳通知"
            updated = True
    
    if updated:
        db.commit()


def get_prescriptions(
    db: Session,
    search: Optional[str] = None,
    status_filter: Optional[str] = None
) -> List[models.Prescription]:
    """取得所有慢箋清單"""
    # 先做自動狀態更新檢查
    check_and_update_due_statuses(db)

    query = db.query(models.Prescription).options(joinedload(models.Prescription.histories))

    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            or_(
                models.Prescription.patient_name.ilike(s),
                models.Prescription.phone.ilike(s),
                models.Prescription.drug_name.ilike(s),
                models.Prescription.notes.ilike(s)
            )
        )

    if status_filter:
        if status_filter == "urgent":
            # 需通知：今日或逾期，且非已聯絡
            today = date.today()
            query = query.filter(
                models.Prescription.reminder_date <= today,
                models.Prescription.status != "已聯絡病患"
            )
        elif status_filter == "upcoming":
            # 3天內到期
            today = date.today()
            three_days_later = today + timedelta(days=3)
            query = query.filter(
                models.Prescription.reminder_date > today,
                models.Prescription.reminder_date <= three_days_later
            )
        elif status_filter != "all":
            query = query.filter(models.Prescription.status == status_filter)

    # 預設依提醒日期升序排列（最急的在最前）
    return query.order_by(asc(models.Prescription.reminder_date), desc(models.Prescription.id)).all()


def get_prescription(db: Session, prescription_id: int) -> Optional[models.Prescription]:
    return db.query(models.Prescription).options(
        joinedload(models.Prescription.histories)
    ).filter(models.Prescription.id == prescription_id).first()


def create_prescription(db: Session, data: schemas.PrescriptionCreate) -> models.Prescription:
    db_obj = models.Prescription(
        patient_name=data.patient_name.strip(),
        phone=data.phone.strip() if data.phone else "",
        drug_name=data.drug_name.strip(),
        reminder_date=data.reminder_date,
        default_interval_days=data.default_interval_days or 25,
        status=data.status or "空白",
        notes=data.notes.strip() if data.notes else ""
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def update_prescription(
    db: Session, prescription_id: int, data: schemas.PrescriptionUpdate
) -> Optional[models.Prescription]:
    db_obj = get_prescription(db, prescription_id)
    if not db_obj:
        return None

    update_data = data.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        if val is not None:
            if isinstance(val, str):
                setattr(db_obj, field, val.strip())
            else:
                setattr(db_obj, field, val)

    db_obj.updated_at = datetime.now()
    db.commit()
    db.refresh(db_obj)
    return db_obj


def delete_prescription(db: Session, prescription_id: int) -> bool:
    db_obj = get_prescription(db, prescription_id)
    if not db_obj:
        return False
    db.delete(db_obj)
    db.commit()
    return True


def complete_refill(
    db: Session, prescription_id: int, req: schemas.RefillActionRequest
) -> Optional[models.Prescription]:
    """
    一鍵完成領藥並自動展延下一次提醒：
    1. 寫入領藥歷史記錄 (日期、藥名、備註)
    2. 計算下一期提醒日期 (自訂日期 或 今日+間隔天數)
    3. 重設狀態為空白 (停止跳提醒)
    """
    db_obj = get_prescription(db, prescription_id)
    if not db_obj:
        return None

    dispense_date = req.dispense_date or date.today()
    drug_name = req.drug_name or db_obj.drug_name

    # 1. 建立歷史紀錄
    history = models.DispenseHistory(
        prescription_id=db_obj.id,
        dispense_date=dispense_date,
        drug_name=drug_name,
        notes=req.history_notes or "定期領藥完成"
    )
    db.add(history)

    # 2. 計算下次提醒日期
    if req.custom_next_date:
        next_reminder = req.custom_next_date
    else:
        interval = req.next_interval_days or db_obj.default_interval_days or 25
        next_reminder = dispense_date + timedelta(days=interval)
        db_obj.default_interval_days = interval

    # 3. 更新慢箋記錄
    db_obj.reminder_date = next_reminder
    db_obj.status = req.reset_status if req.reset_status is not None else "空白"
    db_obj.updated_at = datetime.now()

    db.commit()
    db.refresh(db_obj)
    return db_obj


def add_dispense_history(
    db: Session, prescription_id: int, data: schemas.DispenseHistoryCreate
) -> Optional[models.DispenseHistory]:
    db_obj = get_prescription(db, prescription_id)
    if not db_obj:
        return None

    history = models.DispenseHistory(
        prescription_id=prescription_id,
        dispense_date=data.dispense_date,
        drug_name=data.drug_name.strip(),
        notes=data.notes.strip() if data.notes else ""
    )
    db.add(history)
    db.commit()
    db.refresh(history)
    return history


def delete_dispense_history(db: Session, history_id: int) -> bool:
    history = db.query(models.DispenseHistory).filter_by(id=history_id).first()
    if not history:
        return False
    db.delete(history)
    db.commit()
    return True


def get_dashboard_stats(db: Session):
    """計算 Dashboard 核心統計數字"""
    today = date.today()
    three_days_later = today + timedelta(days=3)
    first_day_of_month = date(today.year, today.month, 1)

    # 先做自動狀態更新檢查
    check_and_update_due_statuses(db)

    # 全部慢箋
    total_prescriptions = db.query(models.Prescription).count()

    # 今日/逾期 且需提醒 (狀態非「已聯絡病患」)
    urgent_count = db.query(models.Prescription).filter(
        models.Prescription.reminder_date <= today,
        models.Prescription.status != "已聯絡病患"
    ).count()

    # 3天內即將到期
    upcoming_count = db.query(models.Prescription).filter(
        models.Prescription.reminder_date > today,
        models.Prescription.reminder_date <= three_days_later
    ).count()

    # 本月已完成領藥人次
    monthly_dispensed_count = db.query(models.DispenseHistory).filter(
        models.DispenseHistory.dispense_date >= first_day_of_month,
        models.DispenseHistory.dispense_date <= today
    ).count()

    # 急需通知的病患清單 (最多先取 10 筆顯示在首頁)
    urgent_patients = db.query(models.Prescription).filter(
        models.Prescription.reminder_date <= today,
        models.Prescription.status != "已聯絡病患"
    ).order_by(asc(models.Prescription.reminder_date)).limit(10).all()

    return {
        "total_prescriptions": total_prescriptions,
        "urgent_count": urgent_count,
        "upcoming_count": upcoming_count,
        "monthly_dispensed_count": monthly_dispensed_count,
        "urgent_patients": urgent_patients,
        "today": today
    }


def get_presets(db: Session, category: str) -> List[models.PresetItem]:
    return db.query(models.PresetItem).filter_by(category=category).order_by(
        asc(models.PresetItem.sort_order), asc(models.PresetItem.id)
    ).all()


def create_preset(db: Session, data: schemas.PresetItemCreate) -> models.PresetItem:
    item = models.PresetItem(
        category=data.category,
        name=data.name.strip(),
        sort_order=data.sort_order or 0,
        is_system=False
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def delete_preset(db: Session, preset_id: int) -> bool:
    item = db.query(models.PresetItem).filter_by(id=preset_id).first()
    if not item:
        return False
    db.delete(item)
    db.commit()
    return True


# ==========================================
# 衛教資料庫 CRUD (Education Articles)
# ==========================================

def get_education_articles(
    db: Session,
    search: Optional[str] = None,
    tag: Optional[str] = None
) -> List[models.EducationArticle]:
    """取得衛教文章清單 (置頂優先、自訂順序升序、ID降序)"""
    query = db.query(models.EducationArticle)

    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            or_(
                models.EducationArticle.title.ilike(s),
                models.EducationArticle.content.ilike(s),
                models.EducationArticle.tags.ilike(s)
            )
        )

    if tag and tag.strip():
        t = f"%{tag.strip()}%"
        query = query.filter(models.EducationArticle.tags.ilike(t))

    return query.order_by(
        desc(models.EducationArticle.is_pinned),
        asc(models.EducationArticle.sort_order),
        desc(models.EducationArticle.id)
    ).all()


def get_education_article(db: Session, article_id: int) -> Optional[models.EducationArticle]:
    return db.query(models.EducationArticle).filter_by(id=article_id).first()


def create_education_article(
    db: Session, data: schemas.EducationArticleCreate
) -> models.EducationArticle:
    # 取得目前最大的 sort_order
    max_order = db.query(models.EducationArticle.sort_order).order_by(
        desc(models.EducationArticle.sort_order)
    ).first()
    next_order = (max_order[0] + 1) if max_order and max_order[0] is not None else 1

    obj = models.EducationArticle(
        title=data.title.strip(),
        content=data.content,
        tags=data.tags.strip() if data.tags else "",
        is_pinned=data.is_pinned or False,
        sort_order=data.sort_order if data.sort_order != 0 else next_order
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def update_education_article(
    db: Session, article_id: int, data: schemas.EducationArticleUpdate
) -> Optional[models.EducationArticle]:
    obj = get_education_article(db, article_id)
    if not obj:
        return None

    update_data = data.model_dump(exclude_unset=True)
    for field, val in update_data.items():
        if val is not None:
            if isinstance(val, str) and field != "content":
                setattr(obj, field, val.strip())
            else:
                setattr(obj, field, val)

    obj.updated_at = datetime.now()
    db.commit()
    db.refresh(obj)
    return obj


def delete_education_article(db: Session, article_id: int) -> bool:
    obj = get_education_article(db, article_id)
    if not obj:
        return False
    db.delete(obj)
    db.commit()
    return True


def toggle_pin_article(db: Session, article_id: int) -> Optional[models.EducationArticle]:
    """切換文章置頂狀態"""
    obj = get_education_article(db, article_id)
    if not obj:
        return None
    obj.is_pinned = not obj.is_pinned
    obj.updated_at = datetime.now()
    db.commit()
    db.refresh(obj)
    return obj


def reorder_articles(db: Session, ordered_ids: List[int]) -> bool:
    """拖曳重新排序：依傳入的 ID 順序更新 sort_order"""
    for index, art_id in enumerate(ordered_ids):
        db.query(models.EducationArticle).filter_by(id=art_id).update({"sort_order": index + 1})
    db.commit()
    return True


def get_all_education_tags(db: Session) -> List[str]:
    """獲取目前所有文章中出現過的不重複 Hashtags"""
    articles = db.query(models.EducationArticle.tags).filter(
        models.EducationArticle.tags != ""
    ).all()
    tag_set = set()
    for (tag_str,) in articles:
        if tag_str:
            for t in tag_str.split(","):
                cleaned = t.strip().lstrip("#")
                if cleaned:
                    tag_set.add(cleaned)
    return sorted(list(tag_set))

