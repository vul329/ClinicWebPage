from datetime import datetime, date
from sqlalchemy import Column, Integer, String, Text, Date, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import relationship
from .database import Base

class Prescription(Base):
    __tablename__ = "prescriptions"

    id = Column(Integer, primary_key=True, index=True)
    patient_name = Column(String(100), nullable=False, index=True)
    phone = Column(String(50), nullable=True, default="")
    drug_name = Column(String(200), nullable=False)
    reminder_date = Column(Date, nullable=False, index=True)
    default_interval_days = Column(Integer, default=25)
    status = Column(String(50), default="空白")  # '空白', '已聯絡病患', '持續跳通知', 或自訂
    notes = Column(Text, nullable=True, default="")
    
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    # 領藥歷史關聯
    histories = relationship(
        "DispenseHistory",
        back_populates="prescription",
        cascade="all, delete-orphan",
        order_by="desc(DispenseHistory.dispense_date)"
    )

    @property
    def remaining_days(self) -> int:
        """計算距離今日的剩餘天數 (小於等於 0 代表已到期或逾期)"""
        today = date.today()
        if self.reminder_date:
            return (self.reminder_date - today).days
        return 0

    @property
    def is_urgent(self) -> bool:
        """是否屬於需要提醒狀態 (到期且未標記為已聯絡)"""
        if self.status == "已聯絡病患":
            return False
        return self.remaining_days <= 0


class DispenseHistory(Base):
    __tablename__ = "dispense_histories"

    id = Column(Integer, primary_key=True, index=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id", ondelete="CASCADE"), nullable=False)
    dispense_date = Column(Date, nullable=False, default=date.today)
    drug_name = Column(String(200), nullable=False)
    notes = Column(String(255), nullable=True, default="")
    created_at = Column(DateTime, default=datetime.now)

    prescription = relationship("Prescription", back_populates="histories")


class PresetItem(Base):
    __tablename__ = "preset_items"

    id = Column(Integer, primary_key=True, index=True)
    category = Column(String(20), nullable=False, index=True)  # 'drug' 或 'status'
    name = Column(String(100), nullable=False)
    sort_order = Column(Integer, default=0)
    is_system = Column(Boolean, default=False)


class EducationArticle(Base):
    __tablename__ = "education_articles"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False, index=True)
    content = Column(Text, nullable=False, default="")  # HTML 富文本內容
    tags = Column(String(255), nullable=True, default="")  # 逗號分隔的 Hashtags，如 "高血壓,飲食衛教"
    is_pinned = Column(Boolean, default=False, index=True)  # 是否置頂
    sort_order = Column(Integer, default=0, index=True)  # 排序順序 (數字越小越前)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

