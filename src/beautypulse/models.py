from pydantic import BaseModel, Field

from .taxonomy import Aspect, IssueType, Language, Sentiment


class AspectSentiment(BaseModel):
    aspect: Aspect
    sentiment: Sentiment
    evidence: str = Field(description="exact quote copied from the review")


class Extraction(BaseModel):
    """Structured output the LLM must return. Validated by Pydantic, never trusted raw."""

    language: Language
    aspects: list[AspectSentiment] = Field(default_factory=list, max_length=8)
    issue_type: IssueType
    severity: int = Field(ge=0, le=3)
    safety_flag: bool
    safety_reason: str = ""
    positive_attributes: list[str] = Field(default_factory=list, max_length=5)
    unmet_needs: list[str] = Field(default_factory=list, max_length=3)
    confidence: float = Field(ge=0, le=1)


class ReviewIn(BaseModel):
    id: str
    text: str
    source: str
    source_licence: str
    is_synthetic: bool
    product_ref: str | None = None
    category: str | None = None
    rating: int | None = None
    created_at: str | None = None
