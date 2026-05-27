"""Scan target company career pages for matching job listings."""

import hashlib
import logging
import re
from datetime import datetime

import requests

from config.settings import load_target_companies, TargetCompany
from src.models.schemas import JobListing

logger = logging.getLogger(__name__)


# --- Job ID (must match job_scanner._generate_job_id) ---


def _generate_job_id(title: str, company: str, location: str) -> str:
    """Generate a deterministic job ID matching job_scanner convention."""
    raw = f"{title.lower().strip()}|{company.lower().strip()}|{location.lower().strip()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


# --- Platform Adapters ---


def _fetch_greenhouse_jobs(board_id: str) -> list[dict]:
    """Fetch all jobs from a Greenhouse job board API."""
    url = f"https://boards-api.greenhouse.io/v1/boards/{board_id}/jobs?content=true"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    return resp.json().get("jobs", [])


def _parse_greenhouse_job(raw: dict, company_name: str) -> JobListing | None:
    """Parse a Greenhouse API job into a JobListing."""
    try:
        title = raw.get("title", "")
        location = raw.get("location", {}).get("name", "")
        description_html = raw.get("content", "")
        description = re.sub(r"<[^>]+>", " ", description_html)
        description = re.sub(r"\s+", " ", description).strip()

        return JobListing(
            job_id=_generate_job_id(title, company_name, location),
            title=title,
            company=company_name,
            location=location,
            description=description,
            apply_link=raw.get("absolute_url"),
            source="careers_page",
            date_posted=raw.get("updated_at"),
            detected_via=f"careers_page:greenhouse:{company_name.lower()}",
            date_found=datetime.utcnow(),
        )
    except Exception as e:
        logger.error(f"Failed to parse Greenhouse job for {company_name}: {e}")
        return None


def _fetch_smartrecruiters_jobs(company_id: str) -> list[dict]:
    """Fetch all jobs from SmartRecruiters API (paginated)."""
    all_jobs = []
    offset = 0
    limit = 100

    while True:
        url = (
            f"https://api.smartrecruiters.com/v1/companies/{company_id}"
            f"/postings?offset={offset}&limit={limit}"
        )
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        content = data.get("content", [])
        if not content:
            break
        all_jobs.extend(content)

        total = data.get("totalFound", 0)
        offset += limit
        if offset >= total:
            break

    return all_jobs


def _parse_smartrecruiters_job(raw: dict, company_name: str) -> JobListing | None:
    """Parse a SmartRecruiters API job into a JobListing."""
    try:
        title = raw.get("name", "")
        loc = raw.get("location", {})
        location = f"{loc.get('city', '')}, {loc.get('country', '')}".strip(", ")

        description = ""
        sections = raw.get("jobAd", {}).get("sections", {})
        for key in ["jobDescription", "qualifications", "additionalInformation"]:
            text = sections.get(key, {}).get("text", "")
            if text:
                description += text + "\n\n"
        description = re.sub(r"<[^>]+>", " ", description)
        description = re.sub(r"\s+", " ", description).strip()

        apply_link = raw.get("applyUrl") or raw.get("ref")

        return JobListing(
            job_id=_generate_job_id(title, company_name, location),
            title=title,
            company=company_name,
            location=location,
            description=description,
            apply_link=apply_link,
            source="careers_page",
            date_posted=raw.get("releasedDate"),
            detected_via=f"careers_page:smartrecruiters:{company_name.lower()}",
            date_found=datetime.utcnow(),
        )
    except Exception as e:
        logger.error(f"Failed to parse SmartRecruiters job for {company_name}: {e}")
        return None


def _fetch_ashby_jobs(board_id: str) -> list[dict]:
    """Fetch all jobs from Ashby posting API."""
    url = f"https://api.ashbyhq.com/posting-api/job-board/{board_id}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    return resp.json().get("jobs", [])


def _parse_ashby_job(raw: dict, company_name: str) -> JobListing | None:
    """Parse an Ashby API job into a JobListing."""
    try:
        title = raw.get("title", "")
        location = raw.get("location", "")

        description = raw.get("descriptionPlain", "")
        if not description:
            html = raw.get("descriptionHtml", "")
            description = re.sub(r"<[^>]+>", " ", html)
            description = re.sub(r"\s+", " ", description).strip()

        return JobListing(
            job_id=_generate_job_id(title, company_name, location),
            title=title,
            company=company_name,
            location=location,
            description=description,
            apply_link=raw.get("jobUrl"),
            source="careers_page",
            date_posted=raw.get("publishedAt"),
            detected_via=f"careers_page:ashby:{company_name.lower()}",
            date_found=datetime.utcnow(),
        )
    except Exception as e:
        logger.error(f"Failed to parse Ashby job for {company_name}: {e}")
        return None


# --- Filtering ---


def _matches_role_filters(
    job: JobListing, title_patterns: list[str], location_patterns: list[str]
) -> bool:
    """Check if a job matches configured role and location filters."""
    title_lower = job.title.lower()
    title_match = False
    for pattern in title_patterns:
        try:
            if re.search(pattern.lower(), title_lower):
                title_match = True
                break
        except re.error:
            if pattern.lower() in title_lower:
                title_match = True
                break

    if not title_match:
        return False

    if not location_patterns:
        return True

    location_lower = job.location.lower()
    for pattern in location_patterns:
        if pattern.lower() in location_lower:
            return True

    return False


# --- Dispatchers ---


def _fetch_company_jobs(company: TargetCompany) -> list[dict]:
    """Dispatch to the correct platform adapter."""
    if company.platform == "greenhouse":
        return _fetch_greenhouse_jobs(company.board_id)
    elif company.platform == "smartrecruiters":
        return _fetch_smartrecruiters_jobs(company.company_id)
    elif company.platform == "ashby":
        return _fetch_ashby_jobs(company.board_id)
    else:
        logger.warning(f"Unsupported platform '{company.platform}' for {company.name}")
        return []


def _parse_company_jobs(
    raw_jobs: list[dict], company: TargetCompany
) -> list[JobListing | None]:
    """Dispatch to the correct platform parser."""
    if company.platform == "greenhouse":
        return [_parse_greenhouse_job(r, company.name) for r in raw_jobs]
    elif company.platform == "smartrecruiters":
        return [_parse_smartrecruiters_job(r, company.name) for r in raw_jobs]
    elif company.platform == "ashby":
        return [_parse_ashby_job(r, company.name) for r in raw_jobs]
    else:
        return []


# --- Main Entry Point ---


def scan_career_pages() -> list[JobListing]:
    """Scan all enabled target company career pages for matching jobs.

    Returns list[JobListing] compatible with the existing pipeline.
    """
    config = load_target_companies()

    if not config.enabled:
        logger.info("Career page scanning is disabled")
        return []

    all_jobs: list[JobListing] = []
    seen_ids: set[str] = set()

    for company in config.enabled_companies:
        logger.info(f"Scanning career page: {company.name} ({company.platform})")

        try:
            raw_jobs = _fetch_company_jobs(company)
            parsed_jobs = _parse_company_jobs(raw_jobs, company)

            matched = 0
            for job in parsed_jobs:
                if job and job.job_id not in seen_ids:
                    if _matches_role_filters(
                        job, config.title_patterns, config.location_patterns
                    ):
                        seen_ids.add(job.job_id)
                        all_jobs.append(job)
                        matched += 1

            logger.info(
                f"  {company.name}: {len(raw_jobs)} total, "
                f"{len(parsed_jobs)} parsed, {matched} matched filters"
            )

        except Exception as e:
            logger.error(f"Failed to scan {company.name}: {e}")

    logger.info(
        f"Career page scan complete: {len(all_jobs)} matching jobs "
        f"from {len(config.enabled_companies)} companies"
    )
    return all_jobs
