from datetime import datetime

from sqlalchemy import Column, DateTime, String, Text

from app.core.database import Base


class AppSetting(Base):
    """Small key/value settings an HR Head changes from the portal at runtime.

    Used for the face-attendance model connection (its address moves whenever
    the model is redeployed), so it lives in the database rather than in .env.
    """

    __tablename__ = "app_settings"

    key        = Column(String(100), primary_key=True)
    value      = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
