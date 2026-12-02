
import json
import os
from pathlib import Path
from uuid import UUID
from datetime import datetime, timezone
from uuid import uuid4


REPORTS_DIR = Path(__file__).resolve().parents[3] / "reports"


def generate_report(job_id: UUID, payload: dict) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    report_path = REPORTS_DIR / f"{job_id}.json"

    if report_path.exists():
        print(f"Report already exists for job {job_id}. Skipping generation.")
        return

    temp_path = REPORTS_DIR / f"{job_id}.{uuid4().hex}.tmp"

    report = {
        "job_id": str(job_id),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "report_data": payload
    }

    try:
        with open(temp_path, "x", encoding="utf-8") as file:
            json.dump(report, file, indent=4)
            file.flush()
            os.fsync(file.fileno())

        try:
            # Publish without overwriting an existing report
            os.link(temp_path, report_path)
            print(f"Report generated successfully: {report_path}")

        except FileExistsError:
            print(f"Report already published for job {job_id}. Reusing it.")

    finally:
        if temp_path.exists():
            temp_path.unlink()
