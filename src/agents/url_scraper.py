"""Scrape job details from manually provided URLs (LinkedIn, Indeed, etc.)."""
import hashlib
import json
import logging
from datetime import datetime
from urllib.parse import urlparse

import requests

from config.settings import settings
from src.models.schemas import JobListing
from src.utils.claude_code_client import query_claude_code, extract_json_from_response

logger = logging.getLogger(__name__)


def fetch_page_text(url: str) -> str:
    """Fetch page content from a URL with browser-like headers."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    resp = requests.get(url, headers=headers, timeout=30, allow_redirects=True)
    resp.raise_for_status()
    return resp.text


def _generate_job_id_from_url(url: str) -> str:
    """Generate a deterministic ID from a URL."""
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def _extract_with_claude(url: str, raw_text: str) -> dict:
    """Use Claude Code to extract structured job details from raw page text."""
    prompt = f"""Extract the job listing details from the following text scraped from {url}.

Return ONLY a JSON object with these fields:
{{
    "title": "job title",
    "company": "company name",
    "location": "job location",
    "description": "full job description text",
    "date_posted": "date if found, else null"
}}

Scraped text:
{raw_text[:15000]}"""

    response_text = query_claude_code(prompt)
    return extract_json_from_response(response_text)


def scrape_job_from_url(url: str, raw_text: str | None = None) -> JobListing:
    """Create a JobListing from a manually provided URL.

    Args:
        url: The job listing URL.
        raw_text: Optional pre-scraped text content. If not provided,
                  the server will attempt to fetch it.
    """
    if not raw_text:
        logger.info(f"Fetching page content from: {url}")
        raw_text = fetch_page_text(url)

    job_id = _generate_job_id_from_url(url)
    source = urlparse(url).netloc.replace("www.", "")

    try:
        details = _extract_with_claude(url, raw_text)
    except Exception as e:
        logger.error(f"Failed to extract job details from {url}: {e}")
        raise

    return JobListing(
        job_id=job_id,
        title=details.get("title", "Unknown Title"),
        company=details.get("company", "Unknown Company"),
        location=details.get("location") or "Not specified",
        description=details.get("description", raw_text[:5000]),
        apply_link=url,
        source=source,
        date_posted=details.get("date_posted"),
        detected_via=f"manual_url:{source}",
        date_found=datetime.utcnow(),
    )
