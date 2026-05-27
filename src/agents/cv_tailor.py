import json
import logging

from config.settings import settings
from src.models.schemas import TailoredCV, MatchAnalysis
from src.utils.claude_code_client import query_claude_code, extract_json_from_response

logger = logging.getLogger(__name__)

TAILORING_PROMPT = """You are an expert CV writer specializing in tailoring resumes for specific roles.

## CRITICAL CONSTRAINT
You must ONLY use information that exists in the original CV below. You may:
- Rephrase bullet points using language from the job description
- Emphasize achievements that align with the role
- Adjust the professional summary/objective to target this role
- Surface relevant skills and experience that might be buried
- Reorder bullet points WITHIN a role to lead with most relevant achievements

You must KEEP work experience in reverse chronological order (most recent first). Do NOT reorder jobs - this looks unprofessional and confuses recruiters.

You must NEVER:
- Add skills, certifications, or tools the candidate doesn't have
- Fabricate experiences, metrics, or achievements
- Invent company names, job titles, or dates
- Add qualifications not present in the original CV
- **CHANGE THE CANDIDATE'S ACTUAL JOB TITLES** — keep their real titles exactly as written

## Professional Summary / Label
For the CV header label, use generic leadership descriptors like "Data & Analytics Leader", "Engineering Leader", or "Technology Executive" — do NOT copy the target job title.

## Candidate Career Goals
{candidate_goals_section}

Use these goals to guide your tailoring emphasis:
- Lead with experience that demonstrates the candidate's target level (leadership scope, team size, strategic impact)
- Emphasize people management, team building, and cross-functional leadership where present in the CV
- Highlight achievements that align with career progression towards the target level
- Frame technical accomplishments in terms of business impact and leadership

## Original CV
{cv_text}

## Target Job
**Title:** {job_title}
**Company:** {company}

**Job Description:**
{job_description}

## Match Analysis (for context)
- Match Score: {match_score}/100
- Matching Skills: {matching_skills}
- Missing Skills: {missing_skills}
- Strengths: {strengths}

## Required Output Format
Respond with ONLY a JSON object (no markdown, no explanation):
{{
    "content_markdown": "<the full tailored CV in clean markdown format>",
    "content_json_resume": {{
        "basics": {{
            "name": "...",
            "label": "...",
            "email": "...",
            "phone": "...",
            "url": "...",
            "summary": "...",
            "location": {{...}}
        }},
        "work": [
            {{
                "name": "company",
                "position": "title",
                "startDate": "YYYY-MM",
                "endDate": "YYYY-MM or Present",
                "highlights": ["bullet1", "bullet2"]
            }}
        ],
        "education": [...],
        "skills": [
            {{"name": "category", "keywords": ["skill1", "skill2"]}}
        ],
        "certifications": [...],
        "projects": [...]
    }},
    "changes_made": [
        "Reordered work experience to lead with data leadership roles",
        "Rephrased summary to emphasize engineering management",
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


def _build_goals_section(candidate_profile: dict | None) -> str:
    """Format candidate profile into career goals text for the tailoring prompt."""
    if not candidate_profile:
        return "No specific career goals provided. Tailor based on job requirements only."
    parts = []

    # Professional identity for CV tailoring
    if candidate_profile.get("professional_summary"):
        parts.append(f"**Professional Identity:** {candidate_profile['professional_summary'].strip()}")

    if candidate_profile.get("key_strengths"):
        parts.append(f"- Key strengths to emphasize: {', '.join(candidate_profile['key_strengths'])}")

    # Current role context - helps tailor the summary
    current_role = candidate_profile.get("current_role", {})
    if current_role:
        teams = current_role.get("teams_managed", [])
        if teams:
            parts.append("- Current teams/scope (use for context):")
            for team in teams:
                name = team.get("name", "")
                impact = team.get("impact", "")
                if name:
                    parts.append(f"  * {name}: {impact}")

    # External activities to potentially highlight
    activities = candidate_profile.get("external_activities", [])
    if activities:
        activity_strs = [f"{a.get('type', '')}: {a.get('focus', '')}" for a in activities]
        parts.append(f"- External activities: {'; '.join(activity_strs)}")

    # Target roles and career context
    if candidate_profile.get("target_roles"):
        parts.append(f"- Target roles: {', '.join(candidate_profile['target_roles'])}")

    if candidate_profile.get("priorities"):
        parts.append(f"- Career priorities: {', '.join(candidate_profile['priorities'])}")

    ctx = candidate_profile.get("career_context", {})
    if ctx:
        parts.append(f"- Current level: {ctx.get('current_level', 'N/A')}")
        parts.append(f"- Target level: {ctx.get('target_level', 'N/A')}")
        if ctx.get("years_experience"):
            parts.append(f"- Years of experience: {ctx['years_experience']}")
        if ctx.get("unique_value_proposition"):
            parts.append(f"- Unique value proposition: {ctx['unique_value_proposition'].strip()}")

    return "\n".join(parts)


def tailor_cv(
    cv_text: str,
    job_id: str,
    job_title: str,
    company: str,
    job_description: str,
    analysis: MatchAnalysis,
    candidate_profile: dict | None = None,
) -> TailoredCV:
    """Tailor a CV for a specific job using Claude Code. No fabrication allowed."""
    prompt = TAILORING_PROMPT.format(
        cv_text=cv_text,
        job_title=job_title,
        company=company,
        job_description=job_description,
        match_score=analysis.match_score,
        matching_skills=", ".join(analysis.matching_skills),
        missing_skills=", ".join(analysis.missing_skills),
        strengths=", ".join(analysis.strengths),
        candidate_goals_section=_build_goals_section(candidate_profile),
    )

    logger.info(f"Tailoring CV for: {job_title} at {company}")

    try:
        data = extract_json_from_response(query_claude_code(prompt))
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse CV tailor response: {e}")
        logger.debug(f"Raw response (first 500 chars): {response_text[:500]}")
        return TailoredCV(
            job_id=job_id,
            content_markdown=f"# Tailoring Failed\n\nCould not parse response: {e}",
            content_json_resume={},
            changes_made=["ERROR: Failed to parse Claude response"],
        )

    return TailoredCV(
        job_id=job_id,
        content_markdown=data.get("content_markdown", ""),
        content_json_resume=data.get("content_json_resume", {}),
        changes_made=data.get("changes_made", []),
    )
