import json
import logging

from config.settings import settings
from src.models.schemas import MatchAnalysis
from src.utils.claude_code_client import query_claude_code, extract_json_from_response

logger = logging.getLogger(__name__)

ANALYSIS_PROMPT = """You are an expert career advisor and resume analyst. Your task is to analyze how well a candidate's CV matches a specific job description AND assess whether this role is a good fit for the candidate's career level and goals.

## Instructions
- Compare the CV against the job description thoroughly
- Be factual and objective — only reference what IS in the CV
- Identify matching qualifications, skills, and experience
- Identify gaps — what the JD requires that the CV doesn't demonstrate
- Provide an honest match score from 0-100
- Determine if the candidate can comfortably apply (ready_to_apply)

### Role Quality Assessment
- **Seniority fit**: Based on the candidate's experience level (years, titles held, scope of responsibility), is this role too junior, right level, or too senior?
- **Role type match**: Does this role genuinely align with the candidate's career direction (e.g., engineering management, data leadership)? Watch for misleading titles — e.g., an "Engineering Manager" role that's actually a senior IC, or a "Head of Data" that's really a data analyst.
- **Red flags**: Flag any concerns such as: unrealistic requirements for the level, role appears misclassified (IC disguised as manager or vice versa), vague JD suggesting poorly defined role, extremely broad scope suggesting understaffing, or requirements that don't match the title.
- **Recommendation**: Based on everything, should the candidate "apply" (strong fit), "consider" (decent but has concerns), or "skip" (poor fit or red flags)?

### Candidate Profile & Deal-Breaker Screening
The candidate has provided a profile describing their career goals and preferences. Use this to heavily influence your scoring:

{candidate_profile_section}

**CRITICAL RULES for deal-breaker screening:**
- If ANY deal-breaker applies, match_score MUST be below 20 and recommendation MUST be "skip"
- Consulting/services firms (Capgemini, Accenture, Deloitte, Kyndryl, Infosys, Wipro, TCS, etc.) = automatic skip
- Non-tech "Engineering Manager" roles (mechanical, civil, construction, manufacturing, defence, food) = automatic skip
- Pure IC roles with no people management = automatic skip
- Weigh company type preferences: product-led tech companies should score higher
- Weigh career progression: roles at the candidate's target level should score higher

## CV Content
{cv_text}

## Job Description
**Title:** {job_title}
**Company:** {company}
**Location:** {location}

{job_description}

## Required Output Format
Respond with ONLY a JSON object (no markdown, no explanation):
{{
    "match_score": <int 0-100>,
    "matching_skills": ["skill1", "skill2", ...],
    "missing_skills": ["skill1", "skill2", ...],
    "experience_gaps": ["gap1", "gap2", ...],
    "strengths": ["strength1", "strength2", ...],
    "overall_assessment": "<2-3 sentence summary>",
    "ready_to_apply": <true/false>,
    "seniority_fit": "<too_junior|right_level|too_senior|unclear>",
    "role_type_match": "<1-2 sentence assessment of how well the role type aligns>",
    "red_flags": ["flag1", "flag2", ...],
    "recommendation": "<apply|consider|skip>"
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


def _build_profile_section(candidate_profile: dict | None) -> str:
    """Format candidate profile dict into prompt text."""
    if not candidate_profile:
        return "No candidate profile provided. Assess based on CV content only."
    parts = []

    # Professional identity
    if candidate_profile.get("professional_summary"):
        parts.append(f"**Professional Summary:** {candidate_profile['professional_summary'].strip()}")

    if candidate_profile.get("key_strengths"):
        parts.append(f"- Key strengths: {', '.join(candidate_profile['key_strengths'])}")

    # Current role context
    current_role = candidate_profile.get("current_role", {})
    if current_role:
        parts.append(f"- Current: {current_role.get('title', '')} at {current_role.get('company', '')} ({current_role.get('tenure', '')})")
        teams = current_role.get("teams_managed", [])
        if teams:
            team_names = [t.get("name", "") for t in teams]
            parts.append(f"- Currently managing: {', '.join(team_names)}")
        if current_role.get("evolution"):
            parts.append(f"- Role evolution: {current_role['evolution'].strip()}")

    # Unique value proposition
    ctx = candidate_profile.get("career_context", {})
    if ctx.get("unique_value_proposition"):
        parts.append(f"- Unique value: {ctx['unique_value_proposition'].strip()}")

    # Target roles and preferences
    if candidate_profile.get("target_roles"):
        parts.append(f"- Target roles: {', '.join(candidate_profile['target_roles'])}")

    prefs = candidate_profile.get("company_preferences", {})
    if prefs.get("preferred_types"):
        parts.append(f"- Preferred company types: {', '.join(prefs['preferred_types'])}")
    if prefs.get("avoid_types"):
        parts.append(f"- Company types to AVOID: {', '.join(prefs['avoid_types'])}")

    if candidate_profile.get("deal_breakers"):
        parts.append(f"- DEAL-BREAKERS (auto-skip if any match): {'; '.join(candidate_profile['deal_breakers'])}")

    if candidate_profile.get("priorities"):
        parts.append(f"- Career priorities: {', '.join(candidate_profile['priorities'])}")

    if ctx:
        parts.append(f"- Current level: {ctx.get('current_level', 'N/A')}")
        parts.append(f"- Target level: {ctx.get('target_level', 'N/A')}")
        parts.append(f"- Years experience: {ctx.get('years_experience', 'N/A')}")

    return "\n".join(parts)


def analyze_resume(
    cv_text: str,
    job_id: str,
    job_title: str,
    company: str,
    location: str,
    job_description: str,
    candidate_profile: dict | None = None,
) -> MatchAnalysis:
    """Analyze how well a CV matches a job description using Claude Code CLI."""
    prompt = ANALYSIS_PROMPT.format(
        cv_text=cv_text,
        job_title=job_title,
        company=company,
        location=location,
        job_description=job_description,
        candidate_profile_section=_build_profile_section(candidate_profile),
    )

    logger.info(f"Analyzing CV match for: {job_title} at {company}")

    try:
        data = extract_json_from_response(query_claude_code(prompt))
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Claude response as JSON: {e}")
        logger.debug(f"Raw response: {response_text}")
        return MatchAnalysis(
            job_id=job_id,
            match_score=0,
            overall_assessment="Analysis failed: could not parse response",
            ready_to_apply=False,
        )

    return MatchAnalysis(
        job_id=job_id,
        match_score=data.get("match_score", 0),
        matching_skills=data.get("matching_skills", []),
        missing_skills=data.get("missing_skills", []),
        experience_gaps=data.get("experience_gaps", []),
        strengths=data.get("strengths", []),
        overall_assessment=data.get("overall_assessment", ""),
        ready_to_apply=data.get("ready_to_apply", False),
        seniority_fit=data.get("seniority_fit", ""),
        role_type_match=data.get("role_type_match", ""),
        red_flags=data.get("red_flags", []),
        recommendation=data.get("recommendation", ""),
    )
