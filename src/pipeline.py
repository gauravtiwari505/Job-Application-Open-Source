import logging
import uuid
from datetime import datetime

from config.settings import settings, load_search_profile, load_candidate_profile
from src.agents.job_scanner import scan_jobs
from src.agents.career_page_scanner import scan_career_pages
from src.agents.resume_analyzer import analyze_resume
from src.agents.cv_tailor import tailor_cv
from src.agents.ats_optimizer import optimize_for_ats
from src.models.schemas import JobDocument, JobListing, PipelineRunLog
from src.storage.local_storage import (
    filter_new_jobs,
    save_job_document,
    save_pipeline_run,
    save_pdf_locally,
)
from src.utils.pdf_parser import extract_text_from_cv
from src.utils.pdf_generator import generate_cv_pdf

logger = logging.getLogger(__name__)


def run_pipeline() -> PipelineRunLog:
    """Execute the full job scanning and CV tailoring pipeline."""
    run_id = str(uuid.uuid4())[:8]
    profile = load_search_profile()
    run_log = PipelineRunLog(run_id=run_id, started_at=datetime.utcnow())
    save_pipeline_run(run_log)

    logger.info(f"Pipeline run {run_id} started")

    try:
        # Step 1: Parse the base CV
        cv_text = extract_text_from_cv(settings.cv_path)
        logger.info(f"Loaded CV: {len(cv_text)} characters")

        # Step 2: Scan for jobs (SerpAPI + career pages)
        serp_jobs = scan_jobs()
        career_jobs = scan_career_pages()

        # Merge and deduplicate by job_id
        seen_ids: set[str] = set()
        all_jobs: list[JobListing] = []
        for job in serp_jobs + career_jobs:
            if job.job_id not in seen_ids:
                seen_ids.add(job.job_id)
                all_jobs.append(job)

        logger.info(
            f"Combined scan: {len(serp_jobs)} from SerpAPI + "
            f"{len(career_jobs)} from career pages = {len(all_jobs)} unique"
        )
        run_log.jobs_found = len(all_jobs)

        # Step 3: Deduplicate against local storage
        new_jobs = filter_new_jobs(all_jobs)
        run_log.jobs_new = len(new_jobs)

        if not new_jobs:
            logger.info("No new jobs found this run")
            run_log.status = "completed"
            run_log.completed_at = datetime.utcnow()
            save_pipeline_run(run_log)
            return run_log

        # Step 4: Process each new job through the agent pipeline
        for job in new_jobs:
            try:
                _process_single_job(job, cv_text)
                run_log.jobs_processed += 1
            except Exception as e:
                logger.error(f"Failed to process job {job.job_id}: {e}")
                run_log.errors.append(f"{job.title} at {job.company}: {str(e)}")

        run_log.status = "completed"

    except Exception as e:
        logger.error(f"Pipeline run {run_id} failed: {e}")
        run_log.status = "failed"
        run_log.errors.append(str(e))

    run_log.completed_at = datetime.utcnow()
    save_pipeline_run(run_log)
    logger.info(
        f"Pipeline run {run_id} finished: "
        f"{run_log.jobs_found} found, {run_log.jobs_new} new, "
        f"{run_log.jobs_processed} processed, {len(run_log.errors)} errors"
    )
    return run_log


def process_single_job_from_url(job: JobListing, force_generate: bool = False) -> JobDocument:
    """Process a single manually-submitted job through the full agent pipeline."""
    cv_text = extract_text_from_cv(settings.cv_path)
    return _process_single_job(job, cv_text, force_generate=force_generate)


def _process_single_job(job: JobListing, cv_text: str, force_generate: bool = False) -> JobDocument:
    """Run a single job through all agents and save to local storage."""
    profile = load_search_profile()
    candidate_profile = load_candidate_profile()
    logger.info(f"Processing: {job.title} at {job.company}")

    # Agent 2: Resume Analyzer
    analysis = analyze_resume(
        cv_text=cv_text,
        job_id=job.job_id,
        job_title=job.title,
        company=job.company,
        location=job.location,
        job_description=job.description,
        candidate_profile=candidate_profile,
    )
    logger.info(f"Match score: {analysis.match_score}/100 (ready: {analysis.ready_to_apply})")

    # Only tailor if score meets threshold
    tailored = None
    ats_optimized = None
    pdf_path = None

    if analysis.match_score >= profile.min_match_score or force_generate:
        # Agent 3: CV Tailor
        tailored = tailor_cv(
            cv_text=cv_text,
            job_id=job.job_id,
            job_title=job.title,
            company=job.company,
            job_description=job.description,
            analysis=analysis,
            candidate_profile=candidate_profile,
        )

        # Agent 4: ATS Optimizer
        ats_optimized = optimize_for_ats(
            tailored_cv=tailored,
            job_id=job.job_id,
            job_title=job.title,
            company=job.company,
            job_description=job.description,
        )
        logger.info(f"ATS score: {ats_optimized.ats_score}/100")

        # Generate and save PDF locally
        try:
            temp_pdf = generate_cv_pdf(ats_optimized.optimized_markdown)
            pdf_path = save_pdf_locally(temp_pdf, job.job_id, job.company)
        except Exception as e:
            logger.error(f"PDF generation failed: {e}")
    else:
        logger.info(f"Skipping tailoring — score {analysis.match_score} below threshold {profile.min_match_score}")

    # Save to local storage
    job_doc = JobDocument(
        job=job,
        analysis=analysis,
        tailored_cv=tailored,
        ats_cv=ats_optimized,
        status="new",
        pdf_url=pdf_path,
    )
    save_job_document(job_doc)

    return job_doc
