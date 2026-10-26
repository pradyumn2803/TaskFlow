from sqlalchemy import select,update
from sqlalchemy.orm import Session
from datetime import datetime,timezone

from uuid import UUID

from app.models.job_outbox import JobOutbox

class JobOutboxRepository:

    @staticmethod
    def get_unpublished_events(
        db:Session,
    )-> list[JobOutbox]:

        statement = (select(JobOutbox).where(JobOutbox.published_at.is_(None))
        .order_by(JobOutbox.created_at.asc()))

        return list(db.scalars(statement).all())

    @staticmethod
    def mark_published(
        event_id:UUID,
        db:Session
    )->None:

        statement=(
            update(JobOutbox).where(JobOutbox.published_at.is_(None),JobOutbox.id == event_id)
            .values(published_at=datetime.now(timezone.utc))
        )

        db.execute(statement)
        db.commit()

    

    