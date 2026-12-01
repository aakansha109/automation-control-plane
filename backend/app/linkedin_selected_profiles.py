"""LinkedIn Lab: manually selected profile import and matching.

Never fetches or sends LinkedIn data; all profile information is operator-supplied.
"""
import csv
import io
import re
from datetime import datetime
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import JSON, DateTime, Integer, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, SessionLocal, utcnow
from .security import Principal, require_admin
from .linkedin_lab_networking import (
    NetworkingEvent, NetworkingRules, ReviewItem, SavedRules, matches,
)

router = APIRouter(prefix="/api/linkedin-lab/networking", tags=["LinkedIn lab selected profiles"])


class ImportedProfile(Base):
    __tablename__ = "linkedin_lab_selected_profiles"
    __table_args__ = (
        UniqueConstraint("profile_url", "direction", name="uq_lab_selected_profile_url_direction"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    profile_url: Mapped[str] = mapped_column(String(320), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    experience: Mapped[int] = mapped_column(Integer, nullable=False)
    location: Mapped[str] = mapped_column(String(120), nullable=False)
    industry: Mapped[str] = mapped_column(String(120), nullable=False)
    skills: Mapped[list] = mapped_column(JSON, nullable=False)
    direction: Mapped[str] = mapped_column(String(12), nullable=False)
    imported_by: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CSVImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv_text: str = Field(min_length=1, max_length=100000)


def linkedin_profile_url(value: str) -> str:
    """Validate a human-supplied member URL; never accept arbitrary outgoing links."""
    try:
        u = urlsplit(value.strip())
        port = u.port  # Forces malformed-port validation.
    except ValueError:
        raise ValueError("Invalid LinkedIn profile URL") from None
    if (
        u.scheme != "https" or u.hostname not in {"linkedin.com", "www.linkedin.com"}
        or u.username is not None or u.password is not None or port is not None
        or not re.fullmatch(r"/in/[a-zA-Z0-9_.~-]{2,110}/?", u.path)
        or u.fragment
    ):
        raise ValueError("Only HTTPS linkedin.com/in/PROFILE links are permitted")
    # Discard optional tracking query parameters; canonicalize host and path.
    return "https://www.linkedin.com" + u.path.rstrip("/").lower() + "/"


def parse_csv(value: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(value.lstrip("\ufeff"), newline=""))
    required = {"profile_url", "name", "title", "experience", "location", "industry", "skills"}
    columns = reader.fieldnames or []
    if (
        len(columns) != len(set(columns))
        or not required.issubset(set(columns))
        or any(column not in required | {"direction"} for column in columns)
    ):
        raise ValueError("CSV columns: profile_url,name,title,experience,location,industry,skills[,direction]")

    items = []
    seen = set()
    for row in reader:
        if len(items) >= 100:
            raise ValueError("At most 100 selected profiles per import")
        if None in row or any(value is None for value in row.values()):
            raise ValueError("Malformed CSV row")
        url = linkedin_profile_url(row["profile_url"])
        direction = (row.get("direction") or "outgoing").strip().lower()
        if direction not in {"outgoing", "incoming"}:
            raise ValueError("Direction must be outgoing or incoming")
        try:
            experience = int(row["experience"].strip())
        except ValueError:
            raise ValueError("Experience must be a whole number of years") from None
        if not 0 <= experience <= 60:
            raise ValueError("Experience must be between 0 and 60 years")
        cleaned = {}
        for field, limit in (("name", 150), ("title", 160), ("location", 120), ("industry", 120)):
            content = row[field].strip()
            if not content or len(content) > limit:
                raise ValueError(f"{field} must contain 1–{limit} characters")
            cleaned[field] = content
        skills = [s.strip() for s in re.split(r"[|;]", row["skills"]) if s.strip()]
        if len(skills) > 30 or any(len(s) > 80 for s in skills):
            raise ValueError("Too many or overly long skills")
        key = (url, direction)
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "profile_url": url, "direction": direction, "experience": experience,
            "skills": skills, **cleaned,
        })
    if not items:
        raise ValueError("CSV contains no selected profiles")
    return items


def public_profile(p: ImportedProfile) -> dict:
    return {
        "id": p.id, "profile_url": p.profile_url,
        "name": p.name, "title": p.title, "experience": p.experience,
        "location": p.location, "industry": p.industry, "skills": p.skills,
        "direction": p.direction, "source": "user_selected",
    }


@router.post("/profiles/import-csv", status_code=201)
def import_selected_csv(body: CSVImport, actor: Principal = Depends(require_admin)):
    try:
        parsed = parse_csv(body.csv_text)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    with SessionLocal.begin() as session:
        existing = set(session.execute(select(ImportedProfile.profile_url, ImportedProfile.direction)).all())
        new_count = sum((p["profile_url"], p["direction"]) not in existing for p in parsed)
        if len(existing) + new_count > 300:
            raise HTTPException(409, "Lab limit: 300 selected profiles")
        created = 0
        for item in parsed:
            identity = (item["profile_url"], item["direction"])
            if identity not in existing:
                session.add(ImportedProfile(id=str(uuid4()), imported_by=actor.username, **item))
                existing.add(identity)
                created += 1
        session.add(NetworkingEvent(
            event="selected_profiles_imported", actor=actor.username,
            data={"submitted": len(parsed), "new_profiles": created, "source": "user_selected"},
        ))
    return {"source": "user_selected", "submitted": len(parsed), "new_profiles": created,
            "duplicates": len(parsed) - created}


@router.get("/profiles")
def selected_profiles(_: Principal = Depends(require_admin)):
    with SessionLocal() as session:
        profiles = session.scalars(select(ImportedProfile).order_by(ImportedProfile.created_at.desc()).limit(300)).all()
        return {"source": "user_selected", "profiles": [public_profile(p) for p in profiles]}


@router.post("/match-imported")
def match_selected_profiles(actor: Principal = Depends(require_admin)):
    with SessionLocal.begin() as session:
        saved = session.get(SavedRules, 1)
        if not saved:
            raise HTTPException(409, "Save networking rules first")
        rules = NetworkingRules.model_validate(saved.rules)
        if not rules.enabled:
            raise HTTPException(409, "Networking rules are paused")
        profiles = session.scalars(select(ImportedProfile).limit(300)).all()
        existing = {(r.candidate_id, r.direction) for r in session.scalars(
            select(ReviewItem).where(ReviewItem.rules_version == saved.version)
        )}
        matched = 0
        created = 0
        for profile in profiles:
            candidate = public_profile(profile)
            candidate_id = "selected-" + profile.id
            candidate["id"] = candidate_id
            result = matches(candidate, rules)
            if result is None:
                continue
            matched += 1
            identity = (candidate_id, candidate["direction"])
            if identity in existing:
                continue
            score, reasons = result
            session.add(ReviewItem(
                id=str(uuid4()), candidate_id=candidate_id, direction=candidate["direction"],
                candidate=candidate, score=score, reasons=reasons,
                rules_version=saved.version, status="pending_review",
            ))
            existing.add(identity)
            created += 1
        session.add(NetworkingEvent(
            event="selected_profiles_matched", actor=actor.username,
            data={"matched": matched, "new_proposals": created, "rules_version": saved.version},
        ))
    return {"source": "user_selected", "matched": matched,
            "new_proposals": created, "rules_version": saved.version}


@router.delete("/profiles/{profile_id}")
def delete_selected_profile(profile_id: str, actor: Principal = Depends(require_admin)):
    with SessionLocal.begin() as session:
        profile = session.get(ImportedProfile, profile_id)
        if profile is None:
            raise HTTPException(404, "Selected profile not found")
        candidate_id = "selected-" + profile.id
        active_items = session.scalars(select(ReviewItem).where(
            ReviewItem.candidate_id == candidate_id,
            ReviewItem.status.in_(["pending_review", "approved_for_manual_action"]),
        )).all()
        for item in active_items:
            item.status = "superseded"
        session.delete(profile)
        session.add(NetworkingEvent(
            event="selected_profile_deleted", actor=actor.username,
            data={"profile_id": profile_id, "superseded": len(active_items)},
        ))
    return {"deleted": True, "superseded": len(active_items)}


class ManualCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=3, max_length=500)


@router.post("/queue/{item_id}/mark-manual")
def mark_manual_action(item_id: str, body: ManualCompletion, actor: Principal = Depends(require_admin)):
    """Operator attests to completing an invitation outside the Lab.

    This is NOT LinkedIn provider confirmation; the audit trail records an
    unverified manual claim and never marks a LinkedIn API send as successful.
    """
    with SessionLocal.begin() as session:
        item = session.get(ReviewItem, item_id)
        if item is None or not item.candidate_id.startswith("selected-"):
            raise HTTPException(404, "Selected-profile review item not found")
        current_rules = session.get(SavedRules, 1)
        if (
            item.status != "approved_for_manual_action"
            or current_rules is None
            or not current_rules.rules.get("enabled")
            or item.rules_version != current_rules.version
        ):
            raise HTTPException(409, "Not an active approved selected-profile action")
        item.status = "manually_completed_unverified"
        item.decided_by = actor.username
        item.decision_note = body.note
        item.decided_at = utcnow()
        session.add(NetworkingEvent(
            event="manual_completion_attested", actor=actor.username,
            data={"item_id": item.id, "source": "user_selected", "provider_verified": False},
        ))
        return {"id": item.id, "status": item.status, "provider_verified": False}
