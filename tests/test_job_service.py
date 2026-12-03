
from types import SimpleNamespace

from sqlalchemy import select, func
from datetime import datetime, timedelta, timezone

from app.models.job import Job, JobStatus
from app.models.job_outbox import JobOutbox
from app.services.job_service import JobService
from app.repositories.job_repository import JobRepository
from app.workers.outbox_publisher import publish_pending_events


def test_create_job_creates_job_and_outbox_event(db_session):
    request = SimpleNamespace(
        job_name="Test Report",
        description="Automated test",
        job_type="GENERATE_REPORT",
        payload={"amount": 5000},
        idempotency_key="test-key-001",
    )

    job = JobService.create_job_service(db_session, request)

    assert job.id is not None
    assert job.status == JobStatus.QUEUED

    events = db_session.scalars(
        select(JobOutbox).where(JobOutbox.job_id == job.id)
    ).all()

    assert len(events) == 1
    assert events[0].event_type == "JOB_CREATED"


def test_same_idempotency_key_returns_existing_job(db_session):
    request = SimpleNamespace(
        job_name="Test Report",
        description="Automated test",
        job_type="GENERATE_REPORT",
        payload={"amount": 5000},
        idempotency_key="test-key-002",
    )

    first_job = JobService.create_job_service(db_session, request)
    second_job = JobService.create_job_service(db_session, request)

    assert first_job.id == second_job.id


def test_different_idempotency_keys_create_separate_jobs(db_session):
    def create_request(key):
        return SimpleNamespace(
            job_name="Test Report",
            description="Automated test",
            job_type="GENERATE_REPORT",
            payload={"amount": 5000},
            idempotency_key=key,
        )

    first_job = JobService.create_job_service(
        db_session, create_request("test-key-003")
    )
    second_job = JobService.create_job_service(
        db_session, create_request("test-key-004")
    )

    assert first_job.id != second_job.id


def test_job_can_only_be_claimed_once(db_session):
    request = SimpleNamespace(
        job_name="Claim Test",
        description="Testing atomic claiming",
        job_type="GENERATE_REPORT",
        payload={"amount": 1000},
        idempotency_key="claim-test-001",
    )

    job = JobService.create_job_service(db_session, request)

    first_claim = JobService.claim_job(
        job_id=job.id,
        db=db_session,
    )

    second_claim = JobService.claim_job(
        job_id=job.id,
        db=db_session,
    )

    db_session.refresh(job)

    assert first_claim is True
    assert second_claim is False
    assert job.status == JobStatus.RUNNING
    assert job.attempt_count == 1
    assert job.started_at is not None





def test_retry_job_reschedules_running_job(db_session):
    request = SimpleNamespace(
        job_name="Retry Test",
        description="Testing retry",
        job_type="GENERATE_REPORT",
        payload={"amount": 1000},
        idempotency_key="retry-test-001",
    )

    job = JobService.create_job_service(db_session, request)

    JobService.claim_job(job_id=job.id, db=db_session)

    retry_time = datetime.now(timezone.utc) + timedelta(minutes=5)

    JobService.retry_job(
        job_id=job.id,
        db=db_session,
        next_retry_at=retry_time,
    )

    db_session.refresh(job)

    assert job.status == JobStatus.PENDING
    assert job.started_at is None
    assert job.error is None
    assert job.next_retry_at == retry_time
    assert job.attempt_count == 1



def test_due_retry_job_is_queued_and_creates_outbox_event(db_session):
    request = SimpleNamespace(
        job_name="Due Retry Test",
        description="Testing retry scheduler",
        job_type="GENERATE_REPORT",
        payload={"amount": 2000},
        idempotency_key="due-retry-test-001",
    )

    job = JobService.create_job_service(db_session, request)

    # Move the job to RUNNING.
    JobService.claim_job(job_id=job.id, db=db_session)

    # Schedule its retry in the past, making it due.
    due_time = datetime.now(timezone.utc) - timedelta(seconds=1)

    JobService.retry_job(
        job_id=job.id,
        db=db_session,
        next_retry_at=due_time,
    )

    # Verify the scheduler can find it.
    due_jobs = JobService.get_due_retry_jobs(db=db_session)

    assert any(due_job.id == job.id for due_job in due_jobs)

    # Claim the due retry.
    claimed = JobService.claim_due_retry_jobs(
        job_id=job.id,
        db=db_session,
    )

    db_session.refresh(job)

    events = db_session.scalars(
        select(JobOutbox).where(
            JobOutbox.job_id == job.id,
            JobOutbox.event_type == "JOB_RETRY",
        )
    ).all()

    assert claimed is True
    assert job.status == JobStatus.QUEUED
    assert job.next_retry_at is None
    assert len(events) == 1
    assert events[0].payload == {"job_id": str(job.id)}


def test_due_retry_job_cannot_be_claimed_twice(db_session):
    request = SimpleNamespace(
        job_name="Duplicate Retry Test",
        description="Testing duplicate retry claims",
        job_type="GENERATE_REPORT",
        payload={"amount": 3000},
        idempotency_key="due-retry-test-002",
    )

    job = JobService.create_job_service(db_session, request)

    JobService.claim_job(job_id=job.id, db=db_session)

    due_time = datetime.now(timezone.utc) - timedelta(seconds=1)

    JobService.retry_job(
        job_id=job.id,
        db=db_session,
        next_retry_at=due_time,
    )

    first_claim = JobService.claim_due_retry_jobs(
        job_id=job.id,
        db=db_session,
    )

    second_claim = JobService.claim_due_retry_jobs(
        job_id=job.id,
        db=db_session,
    )

    events = db_session.scalars(
        select(JobOutbox).where(
            JobOutbox.job_id == job.id,
            JobOutbox.event_type == "JOB_RETRY",
        )
    ).all()

    assert first_claim is True
    assert second_claim is False
    assert len(events) == 1


def test_stale_job_is_detected(db_session):
    request = SimpleNamespace(
        job_name="Stale Detection Test",
        description="Testing stale job detection",
        job_type="GENERATE_REPORT",
        payload={"amount": 1000},
        idempotency_key="stale-test-001",
    )

    job = JobService.create_job_service(db_session, request)
    JobService.claim_job(job_id=job.id, db=db_session)

    job.started_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db_session.commit()

    stale_jobs = JobRepository.get_stale_running_jobs(db_session)

    assert any(item.id == job.id for item in stale_jobs)


def test_stale_job_returns_to_pending_below_retry_limit(db_session):
    request = SimpleNamespace(
        job_name="Stale Recovery Test",
        description="Testing stale recovery",
        job_type="GENERATE_REPORT",
        payload={"amount": 1000},
        idempotency_key="stale-test-002",
    )

    job = JobService.create_job_service(db_session, request)
    JobService.claim_job(job_id=job.id, db=db_session)

    job.started_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db_session.commit()

    recovered = JobRepository.recover_stale_job(
        db=db_session,
        job_id=job.id,
        max_retries=3,
    )

    db_session.refresh(job)

    assert recovered is True
    assert job.status == JobStatus.PENDING
    assert job.started_at is None
    assert job.next_retry_at is not None
    assert job.completed_at is None
    assert job.error == "Worker crashed or timed out"


def test_stale_job_fails_at_retry_limit(db_session):
    request = SimpleNamespace(
        job_name="Stale Failure Test",
        description="Testing maximum retry limit",
        job_type="GENERATE_REPORT",
        payload={"amount": 1000},
        idempotency_key="stale-test-003",
    )

    job = JobService.create_job_service(db_session, request)
    JobService.claim_job(job_id=job.id, db=db_session)

    job.started_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    db_session.commit()

    recovered = JobRepository.recover_stale_job(
        db=db_session,
        job_id=job.id,
        max_retries=1,
    )

    db_session.refresh(job)

    assert recovered is True
    assert job.status == JobStatus.FAILED
    assert job.started_at is None
    assert job.next_retry_at is None
    assert job.completed_at is not None
    assert job.error == "Worker crashed or timed out"


def test_outbox_event_is_published(db_session):
    request = SimpleNamespace(
        job_name="Outbox Test",
        description="Testing outbox publisher",
        job_type="GENERATE_REPORT",
        payload={"amount": 5000},
        idempotency_key="outbox-test-001",
    )

    job = JobService.create_job_service(db_session, request)

    published_job_ids = []

    def fake_enqueue(job_id):
        published_job_ids.append(job_id)

    publish_pending_events(
        db=db_session,
        enqueue=fake_enqueue,
    )

    assert published_job_ids == [str(job.id)]

    events = db_session.scalars(
        select(JobOutbox).where(JobOutbox.job_id == job.id)
    ).all()

    assert len(events) == 1
    assert events[0].published_at is not None


def test_published_event_is_not_published_again(db_session):
    request = SimpleNamespace(
        job_name="Already Published Test",
        description="Testing duplicate publishing",
        job_type="GENERATE_REPORT",
        payload={"amount": 5000},
        idempotency_key="outbox-test-002",
    )

    job = JobService.create_job_service(db_session, request)

    published_job_ids = []

    def fake_enqueue(job_id):
        published_job_ids.append(job_id)

    publish_pending_events(db_session, fake_enqueue)

    # Run the publisher a second time.
    publish_pending_events(db_session, fake_enqueue)

    assert published_job_ids == [str(job.id)]



def test_outbox_event_remains_unpublished_when_enqueue_fails(db_session):
    request = SimpleNamespace(
        job_name="Outbox Failure Test",
        description="Testing enqueue failure",
        job_type="GENERATE_REPORT",
        payload={"amount": 5000},
        idempotency_key="outbox-test-003",
    )

    job = JobService.create_job_service(db_session, request)

    def failing_enqueue(job_id):
        raise ConnectionError("Redis unavailable")

    try:
        publish_pending_events(
            db=db_session,
            enqueue=failing_enqueue,
        )
    except ConnectionError:
        pass

    event = db_session.scalar(
        select(JobOutbox).where(JobOutbox.job_id == job.id)
    )

    db_session.refresh(event)

    assert event.published_at is None

    # Simulate Redis becoming available.
    published_job_ids = []

    publish_pending_events(
        db=db_session,
        enqueue=lambda job_id: published_job_ids.append(job_id),
    )

    db_session.refresh(event)

    assert published_job_ids == [str(job.id)]
    assert event.published_at is not None



