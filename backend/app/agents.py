"""Deterministic local agents. Provider execution is deliberately a separate boundary."""

import re
import hashlib


def words(value: str) -> set[str]:
    return set(re.findall(r"[a-z][a-z0-9+#.-]{1,}", value.lower()))


def email_agent(data: dict) -> dict:
    subject = data["subject"].strip()
    body = data["body"].strip()
    urgent = bool(words(subject + " " + body) & {"urgent", "asap", "deadline", "today"})
    return {
        "agent": "Email agent",
        "priority": "high" if urgent else "normal",
        "summary": f"Email from {data['from_address']} about {subject}.",
        "draft": f"Subject: Re: {subject}\n\nHello,\n\nThank you for your message. I have received it and will review the details before responding.\n\nBest regards,",
        "next_action": "Review and send manually in your authorized mail client.",
    }


def linkedin_agent(data: dict) -> dict:
    topic = data["topic"].strip()
    return {
        "agent": "LinkedIn agent",
        "summary": f"Proposed post on {topic}.",
        "draft": f"A thought on {topic}:\n\nWhat has worked for your team? Share a concrete example in the comments.",
        "next_action": "Review and publish manually or through an approved API integration.",
    }


def recruitment_agent(data: dict) -> dict:
    requirements = words(data["job_requirements"])
    resume = words(data["resume_text"])
    stop = {"and", "the", "for", "with", "from", "you", "are", "this", "that", "have", "will"}
    requirements -= stop
    matched = sorted(requirements & resume)
    missing = sorted(requirements - resume)
    score = round(100 * len(matched) / len(requirements)) if requirements else 0
    return {
        "agent": "Recruitment agent",
        "summary": f"Keyword evidence matched {len(matched)} of {len(requirements)} job terms.",
        "score": score,
        "matched_terms": matched,
        "missing_terms": missing,
        "disclaimer": "Keyword screening is only a triage aid. A recruiter must review the source resume and job criteria.",
        "next_action": "Recruiter review required before contacting the candidate.",
    }


def outreach_agent(data: dict, review: dict) -> dict:
    return {
        **review,
        "agent": "Recruitment + email agents",
        "handoffs": ["Recruitment agent", "Email agent"],
        "draft": (
            f"Subject: Conversation about {data['role']}\n\nHello {data['candidate_name']},\n\n"
            "Thank you for your interest. We would like to discuss your experience and the role. "
            "Please let us know your availability.\n\nBest regards,"
        ),
    }


def prepare(kind: str, data: dict) -> dict:
    if kind == "email":
        return email_agent(data)
    if kind == "linkedin":
        return linkedin_agent(data)
    if kind == "recruitment":
        return recruitment_agent(data)
    if kind == "candidate_outreach":
        return outreach_agent(data, recruitment_agent(data))
    if kind == "skillfelix":
        source = data["source_text"].strip()
        if data["rights"] != "synthetic_demo":
            raise ValueError("Only synthetic demo material is enabled until a licensed source library is connected")
        article = (
            "# Setup time and hold time: a SkillFelix pilot\n\n"
            "Setup time is the interval before a clock edge when data must remain stable. "
            "Hold time is the interval after that edge when data must remain stable. "
            "Both constraints matter when checking whether a register can capture the intended value.\n\n"
            "This is a synthetic teaching draft. A VLSI instructor must validate the wording and any diagrams before publication."
        )
        social = "VLSI basics: setup time is before the clock edge; hold time is after it. Which timing check was hardest when you first learned digital design? [Synthetic demo—review before posting]"
        draft = f"ARTICLE\n{article}\n\nSOCIAL COPY\n{social}"
        return {
            "agent": "SkillFelix content studio",
            "handoffs": ["Evidence check", "Content draft", "Video render", "SEO checklist"],
            "summary": "Synthetic VLSI content packet prepared for review; no real library or website data used.",
            "draft": draft,
            "article": article,
            "social_copy": social,
            "seo": {"title": "Setup Time vs Hold Time in VLSI | SkillFelix", "description": "A beginner guide to setup and hold timing around a clock edge.", "checks": ["Verify terms with a VLSI instructor", "Add a source recording and exact evidence timecodes", "Check Search Console before choosing a target query", "Review the final page with Lighthouse"]},
            "video_script": ["Setup and hold timing", "Setup: data stable before the clock edge", "Hold: data stable after the clock edge", "Review technical accuracy before publishing"],
            "source": {"type": "synthetic_demo", "sha256": hashlib.sha256(source.encode()).hexdigest(), "evidence": "Pilot source text supplied by the application; no recording used"},
            "next_action": "Review the exact draft and rendered demo video. Approval does not publish anything.",
        }
    raise ValueError("Unsupported workflow kind")
