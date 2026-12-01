"""Quality checks for Claude-generated LinkedIn posts."""

import re


def validate_linkedin_draft(topic: str, draft: str) -> None:
    if not draft or len(draft.strip()) < 100:
        raise ValueError("LinkedIn draft is too short")

    lower = draft.casefold()

    forbidden = [
        "do not publish automatically",
        "return only the completed",
        "user request:",
        "as an ai language model",
        "[company]",
        "[email]",
        "example.com",
    ]

    for phrase in forbidden:
        if phrase in lower:
            raise ValueError(
                "LinkedIn draft contains placeholders or instructions"
            )

    hashtags = re.findall(
        r"(?<!\w)#[A-Za-z][A-Za-z0-9_]*",
        draft
    )

    if not 3 <= len(hashtags) <= 6:
        raise ValueError(
            "LinkedIn draft must contain 3 to 6 hashtags"
        )

    if len(set(tag.casefold() for tag in hashtags)) != len(hashtags):
        raise ValueError("LinkedIn draft has duplicate hashtags")

    emails = re.findall(
        r"[\w.+-]+@[^\s<>()]+",
        draft
    )

    for email in emails:
        email = email.rstrip(".,;!?*")
        if email.casefold() not in topic.casefold():
            raise ValueError(
                "LinkedIn draft contains an unprovided email address"
            )

    urls = re.findall(r"https?://[^\s)]+", draft)

    for url in urls:
        url = url.rstrip(".,;!?*")
        if url not in topic:
            raise ValueError(
                "LinkedIn draft contains an unprovided URL"
            )

    if len(topic) > 80 and topic.casefold() in lower:
        raise ValueError("LinkedIn draft copied the entire request")
