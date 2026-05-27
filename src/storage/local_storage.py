"""Local JSON file storage - replaces Firestore."""
import json
import logging
from datetime import datetime
from pathlib import Path

from config.settings import settings
from src.models.schemas import JobDocument, JobListing, PipelineRunLog

logger = logging.getLogger(__name__)

DATA_DIR = Path(settings.data_dir)
JOBS_FILE = DATA_DIR / "jobs.json"
RUNS_FILE = DATA_DIR / "pipeline_runs.json"
CVS_DIR = DATA_DIR / "cvs"


def _ensure_dirs():
    """Ensure data directories exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CVS_DIR.mkdir(parents=True, exist_ok=True)


def _load_jobs() -> dict[str, dict]:
    """Load all jobs from JSON file."""
    _ensure_dirs()
    if not JOBS_FILE.exists():
        return {}
    with open(JOBS_FILE) as f:
        return json.load(f)


def _save_jobs(jobs: dict[str, dict]):
    """Save all jobs to JSON file."""
    _ensure_dirs()
    with open(JOBS_FILE, "w") as f:
        json.dump(jobs, f, indent=2, default=str)


def _load_runs() -> dict[str, dict]:
    """Load pipeline runs from JSON file."""
    _ensure_dirs()
    if not RUNS_FILE.exists():
        return {}
    with open(RUNS_FILE) as f:
        return json.load(f)


def _save_runs(runs: dict[str, dict]):
    """Save pipeline runs to JSON file."""
    _ensure_dirs()
    with open(RUNS_FILE, "w") as f:
        json.dump(runs, f, indent=2, default=str)


# --- Job Documents ---


def save_job_document(doc: JobDocument) -> None:
    """Save or update a job document."""
    jobs = _load_jobs()
    doc_data = doc.model_dump(mode="json")
    doc_data["updated_at"] = datetime.utcnow().isoformat()
    jobs[doc.job.job_id] = doc_data
    _save_jobs(jobs)
    logger.info(f"Saved job: {doc.job.title} at {doc.job.company}")


def get_job_document(job_id: str) -> JobDocument | None:
    """Retrieve a job document by ID."""
    jobs = _load_jobs()
    if job_id in jobs:
        return JobDocument(**jobs[job_id])
    return None


def get_existing_job_ids() -> set[str]:
    """Get all job IDs for deduplication."""
    jobs = _load_jobs()
    return set(jobs.keys())


def job_exists(job_id: str) -> bool:
    """Check if a job with this ID already exists."""
    jobs = _load_jobs()
    return job_id in jobs


def get_existing_apply_links() -> set[str]:
    """Get all apply_link URLs for deduplication."""
    jobs = _load_jobs()
    links = set()
    for data in jobs.values():
        job = data.get("job", {})
        if job.get("apply_link"):
            links.add(job["apply_link"])
    return links


def filter_new_jobs(jobs_list: list[JobListing]) -> list[JobListing]:
    """Filter out jobs that already exist."""
    existing_ids = get_existing_job_ids()
    new_jobs = [j for j in jobs_list if j.job_id not in existing_ids]
    logger.info(f"Filtered: {len(jobs_list)} total -> {len(new_jobs)} new jobs")
    return new_jobs


def list_jobs(
    status: str | None = None,
    min_score: int | None = None,
    limit: int = 50,
) -> list[JobDocument]:
    """List jobs with optional filters."""
    jobs = _load_jobs()

    results = []
    for job_data in jobs.values():
        job_doc = JobDocument(**job_data)

        if status and job_doc.status != status:
            continue
        if min_score and job_doc.analysis and job_doc.analysis.match_score < min_score:
            continue

        results.append(job_doc)

    # Sort by created_at descending
    results.sort(key=lambda x: x.created_at or "", reverse=True)
    return results[:limit]


def update_job_status(job_id: str, status: str) -> bool:
    """Update the application status of a job."""
    jobs = _load_jobs()
    if job_id not in jobs:
        return False
    jobs[job_id]["status"] = status
    jobs[job_id]["updated_at"] = datetime.utcnow().isoformat()
    _save_jobs(jobs)
    return True


def get_job_stats() -> dict:
    """Get summary statistics about jobs."""
    jobs = _load_jobs()

    stats = {
        "total": 0,
        "by_status": {},
        "avg_match_score": 0,
        "high_match_count": 0,
    }
    scores = []

    for data in jobs.values():
        stats["total"] += 1
        status = data.get("status", "new")
        stats["by_status"][status] = stats["by_status"].get(status, 0) + 1

        analysis = data.get("analysis")
        if analysis and analysis.get("match_score"):
            score = analysis["match_score"]
            scores.append(score)
            if score >= 70:
                stats["high_match_count"] += 1

    if scores:
        stats["avg_match_score"] = round(sum(scores) / len(scores), 1)

    return stats


# --- Pipeline Run Logs ---


def save_pipeline_run(run_log: PipelineRunLog) -> None:
    """Save a pipeline run log."""
    runs = _load_runs()
    runs[run_log.run_id] = run_log.model_dump(mode="json")
    _save_runs(runs)


# --- PDF Storage ---


def save_pdf_locally(pdf_path: Path, job_id: str, company: str) -> str:
    """Save a PDF to local storage and return the local path."""
    _ensure_dirs()
    dest_name = f"{job_id}_{company.replace(' ', '_')}.pdf"
    dest_path = CVS_DIR / dest_name

    # Copy the PDF
    import shutil
    shutil.copy(pdf_path, dest_path)

    logger.info(f"Saved PDF to {dest_path}")
    return str(dest_path)
