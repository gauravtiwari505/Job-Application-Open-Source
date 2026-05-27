import hashlib
import hmac
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, BackgroundTasks, Request, Response
from fastapi.responses import FileResponse, RedirectResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from config.settings import settings
from src.pipeline import run_pipeline, process_single_job_from_url
from src.agents.url_scraper import scrape_job_from_url
from src.agents.career_page_scanner import scan_career_pages
from src.storage.local_storage import (
    get_job_document,
    list_jobs,
    update_job_status,
    get_job_stats,
    filter_new_jobs,
    save_job_document,
    save_pipeline_run,
    job_exists,
)
from src.utils.pdf_generator import generate_cv_pdf, WEASYPRINT_AVAILABLE
from src.utils.pdf_parser import extract_text_from_cv

logging.basicConfig(
    level=getattr(logging, settings.pipeline_log_level),
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)

# --- Session management ---
# In-memory session store: {token: expiry_timestamp}
_sessions: dict[str, float] = {}
SESSION_MAX_AGE = 7 * 24 * 3600  # 7 days

# Paths that don't require authentication
PUBLIC_PATHS = {"/health", "/login"}


def _create_session() -> str:
    token = secrets.token_urlsafe(32)
    _sessions[token] = time.time() + SESSION_MAX_AGE
    return token


def _validate_session(token: str) -> bool:
    expiry = _sessions.get(token)
    if not expiry:
        return False
    if time.time() > expiry:
        _sessions.pop(token, None)
        return False
    return True


def _check_api_key(request: Request) -> bool:
    key = request.headers.get("X-Api-Key", "")
    if not key or not settings.app_password:
        return False
    return hmac.compare_digest(key, settings.app_password)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Job Application Agent starting up")
    yield
    logger.info("Job Application Agent shutting down")


app = FastAPI(
    title="Job Application Agent",
    description="Automated job scanning, CV tailoring, and ATS optimization",
    version="1.0.0",
    lifespan=lifespan,
)

# Serve static files (dashboard)
STATIC_DIR = Path(__file__).parent / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    if not settings.app_password:
        return await call_next(request)

    path = request.url.path

    # Allow public paths and static assets
    if path in PUBLIC_PATHS or path.startswith("/static/"):
        return await call_next(request)

    # Check X-Api-Key header (for Cloud Scheduler / programmatic access)
    if _check_api_key(request):
        return await call_next(request)

    # Check session cookie
    session_token = request.cookies.get("session")
    if session_token and _validate_session(session_token):
        return await call_next(request)

    # Not authenticated — redirect browsers to login, return 401 for API calls
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(url="/login", status_code=302)
    return Response(content="Unauthorized", status_code=401)


# --- Request/Response models ---


class RunResponse(BaseModel):
    run_id: str
    status: str
    jobs_found: int
    jobs_new: int
    jobs_processed: int
    errors: list[str]


class SubmitURLRequest(BaseModel):
    url: str
    raw_text: str | None = None  # Optional — server will fetch if not provided
    force_generate: bool = False  # Force CV generation even if below threshold


class StatusUpdateRequest(BaseModel):
    status: str


# --- Auth Endpoints ---


@app.get("/login")
async def login_page():
    """Serve the login page."""
    login_file = STATIC_DIR / "login.html"
    if not login_file.exists():
        raise HTTPException(status_code=404, detail="Login page not found")
    return FileResponse(login_file)


@app.post("/login")
async def login(request: Request):
    """Authenticate with password and set session cookie."""
    form = await request.form()
    password = form.get("password", "")

    if not settings.app_password:
        # No password configured — allow access
        response = RedirectResponse(url="/", status_code=302)
        return response

    if not hmac.compare_digest(str(password), settings.app_password):
        return Response(content="Invalid password", status_code=401)

    token = _create_session()
    response = RedirectResponse(url="/", status_code=302)
    response.set_cookie(
        key="session",
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=False,  # Set to True only if running behind HTTPS in production
    )
    return response


@app.get("/logout")
async def logout(request: Request):
    """Clear session and redirect to login."""
    token = request.cookies.get("session")
    if token:
        _sessions.pop(token, None)
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie("session")
    return response


# --- Endpoints ---


@app.get("/")
async def dashboard():
    """Serve the dashboard."""
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Dashboard not found")
    return FileResponse(index_file)


@app.get("/health")
async def health():
    return {"status": "healthy", "service": "job-application-agent"}


@app.post("/run", response_model=RunResponse)
async def trigger_pipeline(background_tasks: BackgroundTasks):
    """Trigger the full job scanning pipeline. Called by Cloud Scheduler."""
    logger.info("Pipeline triggered")
    run_log = run_pipeline()
    return RunResponse(
        run_id=run_log.run_id,
        status=run_log.status,
        jobs_found=run_log.jobs_found,
        jobs_new=run_log.jobs_new,
        jobs_processed=run_log.jobs_processed,
        errors=run_log.errors,
    )


@app.post("/run/career-pages", response_model=RunResponse)
async def trigger_career_page_scan():
    """Scan target company career pages only (no SerpAPI credits used)."""
    import uuid as _uuid
    from datetime import datetime
    from src.pipeline import _process_single_job
    from src.models.schemas import PipelineRunLog

    run_id = str(_uuid.uuid4())[:8]
    run_log = PipelineRunLog(run_id=run_id, started_at=datetime.utcnow())
    logger.info(f"Career page scan {run_id} started")

    try:
        cv_text = extract_text_from_cv(settings.cv_path)
        career_jobs = scan_career_pages()
        run_log.jobs_found = len(career_jobs)

        new_jobs = filter_new_jobs(career_jobs)
        run_log.jobs_new = len(new_jobs)

        for job in new_jobs:
            try:
                _process_single_job(job, cv_text)
                run_log.jobs_processed += 1
            except Exception as e:
                logger.error(f"Failed to process career page job {job.job_id}: {e}")
                run_log.errors.append(f"{job.title} at {job.company}: {str(e)}")

        run_log.status = "completed"
    except Exception as e:
        logger.error(f"Career page scan {run_id} failed: {e}")
        run_log.status = "failed"
        run_log.errors.append(str(e))

    run_log.completed_at = datetime.utcnow()
    save_pipeline_run(run_log)

    return RunResponse(
        run_id=run_log.run_id,
        status=run_log.status,
        jobs_found=run_log.jobs_found,
        jobs_new=run_log.jobs_new,
        jobs_processed=run_log.jobs_processed,
        errors=run_log.errors,
    )


@app.post("/submit-url")
async def submit_job_url(request: SubmitURLRequest):
    """Submit one or more job URLs for processing.

    Supports multiple URLs separated by commas, newlines, or spaces.
    Processes up to 3 jobs in parallel for faster throughput.
    Skips URLs that have already been processed (returns existing data).
    """
    import re
    import hashlib
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    def _job_id_from_url(url: str) -> str:
        """Generate job ID from URL (must match url_scraper logic)."""
        return hashlib.sha256(url.encode()).hexdigest()[:16]

    # Split by comma, newline, or whitespace and clean up
    urls = [u.strip() for u in re.split(r'[,\n\s]+', request.url) if u.strip() and u.strip().startswith('http')]

    if not urls:
        raise HTTPException(status_code=400, detail="No valid URLs provided")

    results = []
    errors = []
    skipped = []
    MAX_PARALLEL = 3

    def process_url(url: str) -> dict | None:
        """Process a single URL - runs in thread pool. Returns None if already exists."""
        # Check if this URL has already been processed
        job_id = _job_id_from_url(url)
        if job_exists(job_id):
            existing = get_job_document(job_id)
            if existing:
                logger.info(f"Skipping duplicate URL (already processed): {url}")
                return {
                    "job_id": existing.job.job_id,
                    "title": existing.job.title,
                    "company": existing.job.company,
                    "match_score": existing.analysis.match_score if existing.analysis else None,
                    "ats_score": existing.ats_cv.ats_score if existing.ats_cv else None,
                    "status": existing.status,
                    "already_exists": True,
                }

        job = scrape_job_from_url(url=url, raw_text=None)
        job_doc = process_single_job_from_url(job, force_generate=request.force_generate)
        return {
            "job_id": job_doc.job.job_id,
            "title": job_doc.job.title,
            "company": job_doc.job.company,
            "match_score": job_doc.analysis.match_score if job_doc.analysis else None,
            "ats_score": job_doc.ats_cv.ats_score if job_doc.ats_cv else None,
            "status": job_doc.status,
            "already_exists": False,
        }

    # Use semaphore to limit concurrency
    semaphore = asyncio.Semaphore(MAX_PARALLEL)

    async def process_with_semaphore(url: str):
        async with semaphore:
            loop = asyncio.get_event_loop()
            try:
                result = await loop.run_in_executor(None, process_url, url)
                results.append(result)
            except Exception as e:
                errors.append({"url": url, "error": str(e)})

    # Process all URLs with max 3 in parallel
    await asyncio.gather(*[process_with_semaphore(url) for url in urls])

    # Count new vs skipped
    new_count = sum(1 for r in results if not r.get("already_exists"))
    skipped_count = sum(1 for r in results if r.get("already_exists"))

    # Single URL: return single result for backwards compatibility
    if len(urls) == 1 and not errors:
        return results[0]

    return {
        "processed": new_count,
        "skipped": skipped_count,
        "failed": len(errors),
        "results": results,
        "errors": errors,
    }


@app.get("/jobs")
async def get_jobs(
    status: str | None = None,
    min_score: int | None = None,
    limit: int = 50,
):
    """List all jobs with optional filters."""
    jobs = list_jobs(status=status, min_score=min_score, limit=limit)
    return {
        "count": len(jobs),
        "jobs": [
            {
                "job_id": j.job.job_id,
                "title": j.job.title,
                "company": j.job.company,
                "location": j.job.location,
                "match_score": j.analysis.match_score if j.analysis else None,
                "ats_score": j.ats_cv.ats_score if j.ats_cv else None,
                "ready_to_apply": j.analysis.ready_to_apply if j.analysis else False,
                "recommendation": j.analysis.recommendation if j.analysis else None,
                "seniority_fit": j.analysis.seniority_fit if j.analysis else None,
                "status": j.status,
                "source": j.job.source,
                "apply_link": j.job.apply_link,
                "date_found": j.job.date_found.isoformat(),
            }
            for j in jobs
        ],
    }


@app.get("/jobs/{job_id}")
async def get_job(job_id: str):
    """Get full details for a specific job including all CV versions."""
    job_doc = get_job_document(job_id)
    if not job_doc:
        raise HTTPException(status_code=404, detail="Job not found")
    return job_doc.model_dump(mode="json")


@app.patch("/jobs/{job_id}/status")
async def patch_job_status(job_id: str, request: StatusUpdateRequest):
    """Update the application status of a job."""
    valid_statuses = {"new", "reviewed", "applying", "applied", "rejected", "interview"}
    if request.status not in valid_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Must be one of: {valid_statuses}",
        )
    success = update_job_status(job_id, request.status)
    if not success:
        raise HTTPException(status_code=404, detail="Job not found")
    return {"job_id": job_id, "status": request.status}


@app.post("/jobs/{job_id}/regenerate")
async def regenerate_cv(job_id: str):
    """Force regenerate tailored CV and ATS optimization for an existing job."""
    from src.agents.cv_tailor import tailor_cv
    from src.agents.ats_optimizer import optimize_for_ats
    from src.utils.pdf_generator import generate_cv_pdf
    from src.storage.local_storage import save_pdf_locally
    from config.settings import load_candidate_profile

    job_doc = get_job_document(job_id)
    if not job_doc:
        raise HTTPException(status_code=404, detail="Job not found")

    cv_text = extract_text_from_cv(settings.cv_path)
    candidate_profile = load_candidate_profile()

    # Regenerate tailored CV
    tailored = tailor_cv(
        cv_text=cv_text,
        job_id=job_id,
        job_title=job_doc.job.title,
        company=job_doc.job.company,
        job_description=job_doc.job.description,
        analysis=job_doc.analysis,
        candidate_profile=candidate_profile,
    )

    # Regenerate ATS optimization
    ats_optimized = optimize_for_ats(
        tailored_cv=tailored,
        job_id=job_id,
        job_title=job_doc.job.title,
        company=job_doc.job.company,
        job_description=job_doc.job.description,
    )

    # Generate PDF
    pdf_path = None
    try:
        temp_pdf = generate_cv_pdf(ats_optimized.optimized_markdown)
        pdf_path = save_pdf_locally(temp_pdf, job_id, job_doc.job.company)
    except Exception as e:
        logger.error(f"PDF generation failed: {e}")

    # Update job document
    from src.models.schemas import JobDocument as JD
    updated_doc = JD(
        job=job_doc.job,
        analysis=job_doc.analysis,
        tailored_cv=tailored,
        ats_cv=ats_optimized,
        status=job_doc.status,
        pdf_url=pdf_path,
    )
    save_job_document(updated_doc)

    return {
        "job_id": job_id,
        "ats_score": ats_optimized.ats_score,
        "message": "CV regenerated successfully",
    }


@app.get("/jobs/{job_id}/pdf/{pdf_type}")
async def download_pdf(job_id: str, pdf_type: str):
    """Generate and download a PDF for a specific job's CV.

    pdf_type: 'tailored' or 'ats'
    """
    if pdf_type not in ("tailored", "ats"):
        raise HTTPException(status_code=400, detail="pdf_type must be 'tailored' or 'ats'")

    if not WEASYPRINT_AVAILABLE:
        raise HTTPException(status_code=503, detail="PDF generation not available (WeasyPrint missing)")

    job_doc = get_job_document(job_id)
    if not job_doc:
        raise HTTPException(status_code=404, detail="Job not found")

    if pdf_type == "tailored":
        if not job_doc.tailored_cv or not job_doc.tailored_cv.content_markdown:
            raise HTTPException(status_code=404, detail="No tailored CV available for this job")
        markdown = job_doc.tailored_cv.content_markdown
    else:
        if not job_doc.ats_cv or not job_doc.ats_cv.optimized_markdown:
            raise HTTPException(status_code=404, detail="No ATS-optimized CV available for this job")
        markdown = job_doc.ats_cv.optimized_markdown

    company_safe = job_doc.job.company.replace(" ", "_")
    filename = f"{company_safe}_{pdf_type}_cv.pdf"

    pdf_path = generate_cv_pdf(markdown)
    return FileResponse(
        path=str(pdf_path),
        filename=filename,
        media_type="application/pdf",
    )


@app.get("/stats")
async def stats():
    """Get summary statistics about all jobs."""
    return get_job_stats()


# --- Settings Page ---


@app.get("/settings")
async def settings_page():
    """Serve the settings page."""
    settings_file = STATIC_DIR / "settings.html"
    if not settings_file.exists():
        raise HTTPException(status_code=404, detail="Settings page not found")
    return FileResponse(settings_file)


@app.get("/api/settings/status")
async def get_settings_status():
    """Check status of all required components."""
    import subprocess
    import shutil

    # Check Claude Code CLI
    claude_status = {"available": False, "message": "Not installed", "optional": False}
    claude_path = shutil.which("claude")
    if claude_path:
        try:
            result = subprocess.run(
                ["claude", "--version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                version = result.stdout.strip().split("\n")[0]
                claude_status = {"available": True, "message": f"Installed ({version})"}
            else:
                claude_status = {"available": False, "message": "Installed but not authenticated"}
        except Exception as e:
            claude_status = {"available": False, "message": f"Error: {str(e)}"}

    # Check WeasyPrint
    weasyprint_status = {
        "available": WEASYPRINT_AVAILABLE,
        "message": "Ready" if WEASYPRINT_AVAILABLE else "Missing system libraries",
        "optional": False,
    }

    # Check SerpAPI
    serpapi_configured = bool(settings.serpapi_key)
    serpapi_status = {
        "configured": serpapi_configured,
        "message": "Configured" if serpapi_configured else "Not configured (optional)",
        "optional": True,
    }

    # Check config files
    base_dir = Path(__file__).resolve().parent.parent
    config_files = {
        "cv": {"exists": (base_dir / "cv" / "base_cv.md").exists()},
        "candidate_profile": {"exists": (base_dir / "config" / "candidate_profile.yaml").exists()},
        "search_profiles": {"exists": (base_dir / "config" / "search_profiles.yaml").exists()},
    }

    return {
        "claude_code": claude_status,
        "weasyprint": weasyprint_status,
        "serpapi": serpapi_status,
        "config_files": config_files,
    }


@app.post("/api/settings/test-claude")
async def test_claude_connection():
    """Test Claude Code CLI with a simple prompt."""
    import subprocess
    import os

    try:
        env = os.environ.copy()
        env.pop("CLAUDECODE", None)

        result = subprocess.run(
            ["claude", "-p", "Reply with only: OK", "--output-format", "json", "--max-turns", "1"],
            capture_output=True,
            text=True,
            timeout=30,
            env=env,
        )

        if result.returncode == 0:
            return {"success": True, "message": "Claude Code is working correctly!"}
        else:
            return {"success": False, "message": f"Claude Code error: {result.stderr}"}

    except subprocess.TimeoutExpired:
        return {"success": False, "message": "Request timed out. Claude Code may be busy."}
    except FileNotFoundError:
        return {"success": False, "message": "Claude Code CLI not found. Please install it first."}
    except Exception as e:
        return {"success": False, "message": f"Error: {str(e)}"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.main:app", host="0.0.0.0", port=8080, reload=True)
