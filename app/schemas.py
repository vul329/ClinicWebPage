from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict

class DispenseHistoryBase(BaseModel):
    dispense_date: date
    drug_name: str
    notes: Optional[str] = ""

class DispenseHistoryCreate(DispenseHistoryBase):
    pass

class DispenseHistoryOut(DispenseHistoryBase):
    id: int
    prescription_id: int
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class PrescriptionBase(BaseModel):
    patient_name: str
    phone: Optional[str] = ""
    drug_name: str
    reminder_date: date
    default_interval_days: Optional[int] = 25
    status: Optional[str] = "空白"
    notes: Optional[str] = ""

class PrescriptionCreate(PrescriptionBase):
    pass

class PrescriptionUpdate(BaseModel):
    patient_name: Optional[str] = None
    phone: Optional[str] = None
    drug_name: Optional[str] = None
    reminder_date: Optional[date] = None
    default_interval_days: Optional[int] = None
    status: Optional[str] = None
    notes: Optional[str] = None

class PrescriptionOut(PrescriptionBase):
    id: int
    remaining_days: int
    is_urgent: bool
    created_at: datetime
    updated_at: datetime
    histories: List[DispenseHistoryOut] = []
    model_config = ConfigDict(from_attributes=True)


class RefillActionRequest(BaseModel):
    next_interval_days: Optional[int] = 25
    custom_next_date: Optional[date] = None
    dispense_date: Optional[date] = None
    drug_name: Optional[str] = None
    history_notes: Optional[str] = "定期領藥"
    reset_status: Optional[str] = "空白"


class PresetItemBase(BaseModel):
    category: str
    name: str
    sort_order: Optional[int] = 0

class PresetItemCreate(PresetItemBase):
    pass

class PresetItemOut(PresetItemBase):
    id: int
    is_system: bool
    model_config = ConfigDict(from_attributes=True)


class EducationArticleBase(BaseModel):
    title: str
    content: str
    tags: Optional[str] = ""
    is_pinned: Optional[bool] = False
    sort_order: Optional[int] = 0

class EducationArticleCreate(EducationArticleBase):
    pass

class EducationArticleUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    tags: Optional[str] = None
    is_pinned: Optional[bool] = None
    sort_order: Optional[int] = None

class EducationArticleOut(EducationArticleBase):
    id: int
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)

class ReorderArticlesRequest(BaseModel):
    ordered_ids: List[int]

