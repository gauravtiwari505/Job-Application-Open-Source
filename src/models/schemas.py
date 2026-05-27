from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class JobListing(BaseModel):
    job_id: str = Field(description="Unique job ID from source (for deduplication)")
    title: str
    company: str
    location: str = "Not specified"
    description: str
    apply_link: Optional[str] = None
    source: str = "google_jobs"
    date_posted: Optional[str] = None
    detected_via: str = Field(description="Which search query found this job")
    date_found: datetime = Field(default_factory=datetime.utcnow)


class MatchAnalysis(BaseModel):
    job_id: str
    match_score: int = Field(ge=0, le=100, description="0-100 match score")
    matching_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    experience_gaps: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    overall_assessment: str = ""
    ready_to_apply: bool = False
    # Role quality assessment
    seniority_fit: str = Field(default="", description="too_junior | right_level | too_senior | unclear")
    role_type_match: str = Field(default="", description="How well the role type matches candidate goals")
    red_flags: list[str] = Field(default_factory=list, description="Concerns about the role")
    recommendation: str = Field(default="", description="apply | consider | skip")


class TailoredCV(BaseModel):
    job_id: str
    content_markdown: str
    content_json_resume: dict = Field(default_factory=dict)
    changes_made: list[str] = Field(default_factory=list, description="What was changed and why")


class ATSOptimizedCV(BaseModel):
    job_id: str
    ats_score: int = Field(ge=0, le=100, description="ATS compatibility score")
    optimized_markdown: str
    optimized_json_resume: dict = Field(default_factory=dict)
    keywords_added: list[str] = Field(default_factory=list)
    formatting_fixes: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class JobDocument(BaseModel):
    """Full document stored in Firestore for each job."""
    job: JobListing
    analysis: Optional[MatchAnalysis] = None
    tailored_cv: Optional[TailoredCV] = None
    ats_cv: Optional[ATSOptimizedCV] = None
    status: str = Field(
        default="new",
        description="new | reviewed | applying | applied | rejected | interview",
    )
    pdf_url: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class PipelineRunLog(BaseModel):
    """Log entry for each pipeline execution."""
    run_id: str
    started_at: datetime
    completed_at: Optional[datetime] = None
    jobs_found: int = 0
    jobs_new: int = 0
    jobs_processed: int = 0
    errors: list[str] = Field(default_factory=list)
    status: str = "running"  # running | completed | failed
