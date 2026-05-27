import hashlib
import logging
import re
from datetime import datetime

from serpapi.google_search import GoogleSearch

from config.settings import settings, load_search_profile
from src.models.schemas import JobListing

logger = logging.getLogger(__name__)


def _generate_job_id(title: str, company: str, location: str) -> str:
    """Generate a deterministic job ID for deduplication."""
    raw = f"{title.lower().strip()}|{company.lower().strip()}|{location.lower().strip()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _parse_job_result(result: dict, query: str) -> JobListing | None:
    """Parse a single SerpAPI job result into a JobListing."""
    try:
        title = result.get("title", "")
        company = result.get("company_name", "")
        location = result.get("location", "")

        job_id = result.get("job_id") or _generate_job_id(title, company, location)

        return JobListing(
            job_id=job_id,
            title=title,
            company=company,
            location=location,
            description=result.get("description", ""),
            apply_link=_extract_apply_link(result),
            source="google_jobs",
            date_posted=result.get("detected_extensions", {}).get("posted_at"),
            detected_via=query,
            date_found=datetime.utcnow(),
        )
    except Exception as e:
        logger.error(f"Failed to parse job result: {e}")
        return None


def _extract_apply_link(result: dict) -> str | None:
    """Extract the best apply link from job result."""
    apply_options = result.get("apply_options", [])
    if apply_options:
        return apply_options[0].get("link")
    return result.get("share_link") or result.get("related_links", [{}])[0].get("link") if result.get("related_links") else None


def _is_too_old(date_posted: str | None, max_days: int) -> bool:
    """Check if a job posting is older than max_days based on its date_posted string."""
    if not date_posted or max_days <= 0:
        return False
    text = date_posted.lower().strip()
    # Parse patterns like "3 days ago", "1 week ago", "2 months ago"
    match = re.search(r"(\d+)\s*(day|week|month|hour|minute)", text)
    if not match:
        return False
    num = int(match.group(1))
    unit = match.group(2)
    if unit == "hour" or unit == "minute":
        return False  # Always recent enough
    elif unit == "day":
        return num > max_days
    elif unit == "week":
        return (num * 7) > max_days
    elif unit == "month":
        return (num * 30) > max_days
    return False


def scan_jobs() -> list[JobListing]:
    """Scan Google Jobs via SerpAPI for all configured queries and locations."""
    profile = load_search_profile()
    all_jobs: list[JobListing] = []
    seen_ids: set[str] = set()
    max_days = profile.max_days_old
    filtered_old = 0

    for query in profile.search_queries:
        for location in profile.locations:
            logger.info(f"Searching: '{query}' in '{location}'")
            try:
                jobs = _search_single_query(query, location, profile.results_per_query)
                for job in jobs:
                    if job and job.job_id not in seen_ids:
                        # Apply exclusion filters
                        if job.company.lower() in [c.lower() for c in profile.exclude_companies]:
                            logger.debug(f"Excluded: {job.title} at {job.company}")
                            continue
                        # Apply max_days_old filter
                        if _is_too_old(job.date_posted, max_days):
                            logger.debug(f"Too old ({job.date_posted}): {job.title} at {job.company}")
                            filtered_old += 1
                            continue
                        seen_ids.add(job.job_id)
                        all_jobs.append(job)
            except Exception as e:
                logger.error(f"Search failed for '{query}' in '{location}': {e}")

    logger.info(f"Found {len(all_jobs)} unique jobs across all queries ({filtered_old} filtered as too old)")
    return all_jobs


def _search_single_query(query: str, location: str, num_results: int) -> list[JobListing]:
    """Execute a single SerpAPI Google Jobs search."""
    params = {
        "engine": "google_jobs",
        "q": query,
        "location": location,
        "api_key": settings.serpapi_key,
        "num": num_results,
    }

    search = GoogleSearch(params)
    results = search.get_dict()

    if "error" in results:
        logger.error(f"SerpAPI error: {results['error']}")
        return []

    jobs_results = results.get("jobs_results", [])
    logger.info(f"Got {len(jobs_results)} results for '{query}' in '{location}'")

    return [
        job
        for result in jobs_results
        if (job := _parse_job_result(result, query)) is not None
    ]
