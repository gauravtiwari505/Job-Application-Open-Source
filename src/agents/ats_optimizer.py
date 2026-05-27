import json
import logging

from config.settings import settings
from src.models.schemas import ATSOptimizedCV, TailoredCV
from src.utils.claude_code_client import query_claude_code, extract_json_from_response

logger = logging.getLogger(__name__)

ATS_PROMPT = """You are an ATS (Applicant Tracking System) optimization expert. Your job is to optimize a tailored CV to maximize its chances of passing through ATS software.

## CRITICAL CONSTRAINTS
Same as the CV tailor — you must ONLY use information already present in the CV. You may:
- Rephrase to incorporate exact keywords from the job description (where they truthfully apply)
- Fix formatting for ATS compatibility (remove tables, columns, graphics references)
- Ensure standard section headers (Experience, Education, Skills, etc.)
- Optimize bullet point structure (start with action verbs, include metrics where they exist)
- Ensure consistent date formatting
- Add a skills section that aggregates skills mentioned throughout the CV

You must NEVER:
- Add skills or tools the candidate doesn't have
- Fabricate metrics, percentages, or numbers
- Invent experiences or qualifications
- **CHANGE THE CANDIDATE'S ACTUAL JOB TITLES** — keep their real titles exactly as written (e.g., "Head of Data & Analytics", "Engineering Manager"). Do NOT replace them with the target job title.
- **REORDER WORK EXPERIENCE** — keep jobs in reverse chronological order (most recent first). Reordering looks unprofessional.

## Professional Summary / Label
For the CV header label or professional summary, use generic leadership descriptors that are truthful:
- Use terms like "Data & Analytics Leader", "Engineering Leader", "Technology Executive", "Data Executive"
- Do NOT copy the exact target job title (e.g., don't write "Director of Data Engineering" if that's the role they're applying for)
- The label should reflect their actual experience level and domain, not the role they want

## Tailored CV (markdown)
{tailored_cv_markdown}

## Tailored CV (structured)
{tailored_cv_json}

## Job Description
**Title:** {job_title}
**Company:** {company}

{job_description}

## Your Tasks
1. Extract the top keywords from the job description
2. Score the current CV for ATS compatibility (0-100)
3. Optimize the CV for ATS — inject keywords where truthfully applicable
4. List all changes made
5. Provide recommendations for further improvement

## Required Output Format
Respond with ONLY a JSON object (no markdown, no explanation):
{{
    "ats_score": <int 0-100>,
    "optimized_markdown": "<ATS-optimized CV in clean markdown>",
    "optimized_json_resume": {{...same JSON Resume structure...}},
    "keywords_added": ["keyword1", "keyword2", ...],
    "formatting_fixes": ["fix1", "fix2", ...],
    "recommendations": [
        "Consider getting certified in X to close the gap",
        "Add more quantifiable metrics to leadership experience",
        "..."
    ]
}}"""


def _strip_code_fences(text: str) -> str:
    """Strip markdown code fences from response."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()
    return text


def optimize_for_ats(
    tailored_cv: TailoredCV,
    job_id: str,
    job_title: str,
    company: str,
    job_description: str,
) -> ATSOptimizedCV:
    """Optimize a tailored CV for ATS systems using Claude Code."""
    prompt = ATS_PROMPT.format(
        tailored_cv_markdown=tailored_cv.content_markdown,
        tailored_cv_json=json.dumps(tailored_cv.content_json_resume, indent=2),
        job_title=job_title,
        company=company,
        job_description=job_description,
    )

    logger.info(f"ATS-optimizing CV for: {job_title} at {company}")

    try:
        data = extract_json_from_response(query_claude_code(prompt))
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse ATS optimizer response: {e}")
        logger.debug(f"Raw response (first 500 chars): {response_text[:500]}")
        return ATSOptimizedCV(
            job_id=job_id,
            ats_score=0,
            optimized_markdown=tailored_cv.content_markdown,
            optimized_json_resume=tailored_cv.content_json_resume,
            keywords_added=[],
            formatting_fixes=[],
            recommendations=["ERROR: ATS optimization failed — using tailored CV as-is"],
        )

    return ATSOptimizedCV(
        job_id=job_id,
        ats_score=data.get("ats_score", 0),
        optimized_markdown=data.get("optimized_markdown", ""),
        optimized_json_resume=data.get("optimized_json_resume", {}),
        keywords_added=data.get("keywords_added", []),
        formatting_fixes=data.get("formatting_fixes", []),
        recommendations=data.get("recommendations", []),
    )
