"""Lab-only, synthetic LinkedIn networking rules and human review queue.

No LinkedIn API calls, browser control, invitation sending, or acceptance.
Tables are registered with the existing SQLAlchemy Base before init_db().
"""
from datetime import datetime
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import JSON, DateTime, Integer, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, SessionLocal, utcnow
from .security import Principal, require_admin

router = APIRouter(prefix="/api/linkedin-lab/networking", tags=["LinkedIn lab networking"])


class NetworkingRules(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    enabled: bool = True
    job_titles: list[str] = Field(default_factory=list, max_length=20)
    industries: list[str] = Field(default_factory=list, max_length=12)
    locations: list[str] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=30)
    experience_min: int = Field(default=2, ge=0, le=60)
    experience_max: int = Field(default=15, ge=0, le=60)
    min_score: int = Field(default=65, ge=0, le=100)
    propose_outgoing: bool = True
    propose_incoming: bool = True

    @model_validator(mode="after")
    def validate_rules(self):
        if self.experience_min > self.experience_max:
            raise ValueError("Minimum experience cannot exceed maximum")
        if not any((self.job_titles, self.industries, self.locations, self.skills)):
            raise ValueError("Enter at least one professional matching criterion")
        for values in (self.job_titles, self.industries, self.locations, self.skills):
            for value in values:
                if not value or len(value) > 80:
                    raise ValueError("Filter values must have 1–80 characters")
        return self


class SaveRules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    rules: NetworkingRules


class ReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=500)


class SavedRules(Base):
    __tablename__ = "linkedin_lab_networking_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    rules: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReviewItem(Base):
    __tablename__ = "linkedin_lab_networking_review"
    __table_args__ = (UniqueConstraint("candidate_id", "direction", "rules_version", name="uq_lab_networking_proposal"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    candidate_id: Mapped[str] = mapped_column(String(64), nullable=False)
    direction: Mapped[str] = mapped_column(String(12), nullable=False)
    rules_version: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate: Mapped[dict] = mapped_column(JSON, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    reasons: Mapped[list] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="pending_review")
    decision_note: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NetworkingEvent(Base):
    __tablename__ = "linkedin_lab_networking_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event: Mapped[str] = mapped_column(String(60), nullable=False)
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# Fabricated professional profiles; these are not scraped from LinkedIn.
SAMPLE_PROFILES = [
    {"id": "sample-01", "name": "Maya Rao (sample)", "title": "Physical Design Engineer", "experience": 5, "location": "Noida", "industry": "Semiconductors", "skills": ["Innovus", "PnR", "STA"], "direction": "outgoing"},
    {"id": "sample-02", "name": "Arjun Mehta (sample)", "title": "STA Engineer", "experience": 7, "location": "Bengaluru", "industry": "Semiconductors", "skills": ["PrimeTime", "STA", "Timing Closure"], "direction": "incoming"},
    {"id": "sample-03", "name": "Neha Shah (sample)", "title": "Physical Design Lead", "experience": 12, "location": "Noida", "industry": "Semiconductors", "skills": ["Innovus", "ICC2", "PnR"], "direction": "outgoing"},
    {"id": "sample-04", "name": "Dev Patel (sample)", "title": "RTL Design Engineer", "experience": 3, "location": "Pune", "industry": "Semiconductors", "skills": ["SystemVerilog", "RTL", "Lint"], "direction": "incoming"},
    {"id": "sample-05", "name": "Aisha Verma (sample)", "title": "Technical Recruiter", "experience": 5, "location": "Delhi", "industry": "Staffing", "skills": ["Talent Acquisition", "Sourcing"], "direction": "outgoing"},
    {"id": "sample-06", "name": "Rohan Sen (sample)", "title": "Physical Design Engineer", "experience": 1, "location": "Noida", "industry": "Semiconductors", "skills": ["Innovus", "Floorplanning"], "direction": "incoming"},
    {"id": "sample-07", "name": "Priya Iyer (sample)", "title": "STA Engineer", "experience": 9, "location": "Noida", "industry": "Semiconductors", "skills": ["PrimeTime", "Timing Closure", "STA"], "direction": "outgoing"},
    {"id": "sample-08", "name": "Kiran Das (sample)", "title": "Physical Design Engineer", "experience": 8, "location": "Hyderabad", "industry": "Semiconductors", "skills": ["ICC2", "Innovus", "PnR"], "direction": "incoming"},
]

DEFAULT = NetworkingRules(
    job_titles=["Physical Design Engineer", "STA Engineer", "Physical Design Lead"],
    industries=["Semiconductors"],
    locations=["Noida", "Bengaluru"],
    skills=["Innovus", "STA", "PrimeTime", "PnR"],
    experience_min=3, experience_max=12, min_score=65,
)


def matches(profile: dict, rules: NetworkingRules) -> tuple[int, list[str]] | None:
    """Conjunctive professional criteria; skills use an at-least-one condition."""
    if not rules.enabled:
        return None
    direction = profile["direction"]
    if (direction == "outgoing" and not rules.propose_outgoing) or (direction == "incoming" and not rules.propose_incoming):
        return None
    if not rules.experience_min <= profile["experience"] <= rules.experience_max:
        return None
    title = profile["title"].casefold()
    if rules.job_titles and not any(term.casefold() in title for term in rules.job_titles):
        return None
    if rules.industries and not any(term.casefold() == profile["industry"].casefold() for term in rules.industries):
        return None
    if rules.locations and not any(term.casefold() == profile["location"].casefold() for term in rules.locations):
        return None
    skills = {term.casefold() for term in profile["skills"]}
    skill_matches = [term for term in rules.skills if term.casefold() in skills]
    if rules.skills and not skill_matches:
        return None
    score = 0
    reasons = []
    components = [
        (rules.job_titles, 25, "Job title"),
        (True, 20, "Experience"),
        (rules.locations, 20, "Location"),
        (rules.industries, 15, "Industry"),
    ]
    for enabled, value, reason in components:
        if enabled:
            score += value
            reasons.append(reason)
    if rules.skills:
        score += round(20 * len(skill_matches) / len(set(s.casefold() for s in rules.skills)))
        reasons.append("Skills: " + ", ".join(skill_matches))
    else:
        score += 20
    # Missing optional criteria shouldn't automatically lower the score.
    possible = sum(value for enabled, value, _ in components if enabled) + 20
    score = round(100 * score / max(1, possible))
    if score < rules.min_score:
        return None
    return score, reasons


def dump_item(item: ReviewItem) -> dict:
    return {
        "id": item.id, "candidate": item.candidate, "direction": item.direction,
        "score": item.score, "reasons": item.reasons,
        "rules_version": item.rules_version, "status": item.status,
        "decision_note": item.decision_note, "decided_by": item.decided_by,
        "created_at": item.created_at.isoformat(),
    }


@router.get("/capabilities")
def capabilities(_: Principal = Depends(require_admin)):
    return {
        "source": "SYNTHETIC_TEST_PROFILES",
        "sends_invitations": False,
        "accepts_invitations": False,
        "reads_live_linkedin": False,
        "execution": "human_review_only",
    }


@router.get("/rules")
def get_rules(_: Principal = Depends(require_admin)):
    with SessionLocal() as session:
        saved = session.get(SavedRules, 1)
        if saved is None:
            return {"version": 0, "rules": DEFAULT.model_dump(), "updated_at": None}
        return {"version": saved.version, "rules": saved.rules, "updated_at": saved.updated_at.isoformat()}


@router.put("/rules")
def put_rules(body: SaveRules, actor: Principal = Depends(require_admin)):
    with SessionLocal.begin() as session:
        saved = session.get(SavedRules, 1)
        current_version = saved.version if saved else 0
        if body.expected_version != current_version:
            raise HTTPException(409, "Rules changed in another session. Refresh and try again.")
        next_version = current_version + 1
        if saved:
            saved.rules = body.rules.model_dump()
            saved.version = next_version
            saved.updated_at = utcnow()
        else:
            session.add(SavedRules(id=1, version=next_version, rules=body.rules.model_dump(), updated_at=utcnow()))
        stale = list(session.scalars(select(ReviewItem).where(ReviewItem.status.in_(["pending_review", "approved_for_manual_action"]))))
        for item in stale:
            item.status = "superseded"
        session.add(NetworkingEvent(event="rules_saved", actor=actor.username, data={"version": next_version, "enabled": body.rules.enabled, "superseded": len(stale)}))
    return {"version": next_version, "rules": body.rules.model_dump()}


@router.get("/samples")
def samples(_: Principal = Depends(require_admin)):
    return {"source": "synthetic", "profiles": SAMPLE_PROFILES}


@router.post("/match")
def run_match(actor: Principal = Depends(require_admin)):
    with SessionLocal.begin() as session:
        saved = session.get(SavedRules, 1)
        if not saved:
            raise HTTPException(409, "Save the networking rules before matching.")
        rules = NetworkingRules.model_validate(saved.rules)
        if not rules.enabled:
            raise HTTPException(409, "Networking rules are paused.")
        existing = {
            (row.candidate_id, row.direction)
            for row in session.scalars(select(ReviewItem).where(ReviewItem.rules_version == saved.version))
        }
        matched = 0
        created = 0
        for profile in SAMPLE_PROFILES:
            result = matches(profile, rules)
            if result is None:
                continue
            matched += 1
            identity = (profile["id"], profile["direction"])
            if identity in existing:
                continue
            score, reasons = result
            session.add(ReviewItem(
                id=str(uuid4()), candidate_id=profile["id"], direction=profile["direction"],
                candidate=profile, score=score, reasons=reasons,
                rules_version=saved.version, status="pending_review",
            ))
            created += 1
        session.add(NetworkingEvent(event="synthetic_matching_run", actor=actor.username, data={"version": saved.version, "matched": matched, "new_proposals": created}))
        return {"source": "synthetic", "rules_version": saved.version, "matched": matched, "new_proposals": created}


@router.get("/queue")
def queue(_: Principal = Depends(require_admin)):
    with SessionLocal() as session:
        items = session.scalars(select(ReviewItem).order_by(ReviewItem.created_at.desc()).limit(100)).all()
        return {"items": [dump_item(item) for item in items]}


@router.post("/queue/{item_id}/decision")
def review(item_id: str, body: ReviewDecision, actor: Principal = Depends(require_admin)):
    with SessionLocal.begin() as session:
        item = session.get(ReviewItem, item_id)
        if item is None:
            raise HTTPException(404, "Review item not found")
        saved = session.get(SavedRules, 1)
        if item.status != "pending_review":
            raise HTTPException(409, "Review item has already been decided or superseded")
        if not saved or not saved.rules.get("enabled") or saved.version != item.rules_version:
            raise HTTPException(409, "Rules changed or paused. Run matching again.")
        item.status = "approved_for_manual_action" if body.decision == "approve" else "rejected"
        item.decided_by = actor.username
        item.decision_note = body.note
        item.decided_at = utcnow()
        session.add(NetworkingEvent(event="review_" + body.decision, actor=actor.username, data={"item_id": item.id, "rules_version": item.rules_version, "status": item.status}))
        return dump_item(item)


@router.get("/activity")
def activity(_: Principal = Depends(require_admin)):
    with SessionLocal() as session:
        events = session.scalars(select(NetworkingEvent).order_by(NetworkingEvent.id.desc()).limit(30)).all()
        return {"events": [{"id": event.id, "event": event.event, "actor": event.actor, "data": event.data, "created_at": event.created_at.isoformat()} for event in events]}
