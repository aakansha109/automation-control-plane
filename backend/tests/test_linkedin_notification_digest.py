"""Offline unit tests; no real Gmail or Anthropic requests."""
import base64
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from app import linkedin_notification_digest as d


def encode(value):
    return base64.urlsafe_b64encode(value.encode()).decode().rstrip('=')


def example_message(mid='a123', content='Taylor sent you a message about the project.'):
    return {
        'internalDate': str(int(datetime.now(timezone.utc).timestamp()*1000)),
        'payload': {
            'mimeType':'multipart/alternative',
            'headers': [
                {'name':'From','value':'LinkedIn <notifications@linkedin.com>'},
                {'name':'Subject','value':'Taylor sent you a message'},
            ],
            'parts':[{'mimeType':'text/plain','body':{'data':encode(content)}}],
        },
    }


def test_sender_domain_rejects_spoof():
    assert d.linkedin_sender('LinkedIn <notifications@linkedin.com>')
    assert not d.linkedin_sender('LinkedIn <foo@linkedin.com.attacker.example>')
    assert not d.linkedin_sender('fraud@notlinkedin.com')


def test_html_extraction_messaging_url_only():
    html='<p>Sent you a message</p><a href="https://www.linkedin.com/messaging/thread/abc">Reply</a><script>steal</script>'
    text,url=d.email_text({'payload':{'mimeType':'text/html','body':{'data':encode(html)}}})
    assert 'Sent you a message' in text
    assert 'steal' not in text
    assert url == 'https://www.linkedin.com/messaging/thread/abc'
    assert not d.linkedin_message_url('https://linkedin.com.evil.net/messaging/foo')


def test_gmail_list_scans_72h_dedupes_and_excludes_older():
    fresh=example_message()
    older=example_message()
    older['internalDate']=str(int((datetime.now(timezone.utc)-timedelta(hours=90)).timestamp()*1000))
    calls=[]
    def fake_get(_sess,path,params=None):
        calls.append((path,params))
        if path=='/messages': return {'messages':[{'id':'a123'},{'id':'a123'},{'id':'b123'}]}
        if path=='/messages/a123': return fresh
        if path=='/messages/b123': return older
        raise AssertionError(path)
    with patch.object(d,'gmail_get',side_effect=fake_get):
        found,stats=d.collect(object(),datetime.now(timezone.utc))
    assert [m['gmail_id'] for m in found]==['a123']
    assert stats['checked']==2
    assert calls[0][1]['q'].startswith('newer_than:')
    assert all(x[0] != '/messages/'+'a123' for x in calls[2:])


def test_preview_not_represented_as_full_linkedin_thread():
    assert d.likely_message({'subject':'Someone sent you a message'},'Hello')
    assert not d.likely_message({'subject':'Your LinkedIn weekly digest'},'Trending skills')
    assert d.WINDOW_HOURS == 72


def test_consent_required_before_ai_processing():
    with pytest.raises(HTTPException) as e:
        d.require_consent(d.Consent(consent_to_claude=False))
    assert e.value.status_code==422
    d.require_consent(d.Consent(consent_to_claude=True))


def test_viewer_cannot_read_digest():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.security import require_admin
    app = FastAPI()
    app.include_router(d.router)
    app.dependency_overrides[require_admin] = lambda: (_ for _ in ()).throw(HTTPException(403,'Admin only'))
    try:
        with TestClient(app) as client:
            assert client.get('/api/linkedin-lab/digest/status').status_code == 403
    finally:
        app.dependency_overrides.clear()
