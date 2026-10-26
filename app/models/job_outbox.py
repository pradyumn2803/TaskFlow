from app.database import Base
from sqlalchemy.dialects.postgresql import JSONB,UUID
from sqlalchemy import DateTime,ForeignKey,String,Text
from sqlalchemy.orm import mapped_column,Mapped
import uuid
from typing import Any
from datetime import datetime,timezone

class JobOutbox(Base):
    __tablename__ = "job_outbox"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id"),
        nullable=False,
    )

    event_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    payload: Mapped[dict[str,Any]] = mapped_column(
        JSONB,
        nullable=False
    )

    created_at: Mapped[DateTime] =mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    published_at:Mapped[datetime|None]= mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )