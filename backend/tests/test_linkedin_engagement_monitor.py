"""Offline tests: deterministic data; no actual LinkedIn, Apify, Anthropic or posting."""
import os
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

os.environ.setdefault('APP_PASSWORD', 'test-password')
os.environ.setdefault('APP_SECRET', 'test-secret-with-at-least-thirty-two-chars')
os.environ.setdefault('DATABASE_URL', f'sqlite:///{Path(tempfile.gettempdir()) / ("automation-engagement-monitor-v2-" + uuid4().hex + ".db")}')

from fastapi.testclient import TestClient
from app.main import app
from app.security import issue_token
from app import linkedin_engagement_monitor as monitor
from app.db import SessionLocal
from sqlalchemy import select


def auth():
    return {'Authorization': f'Bearer {issue_token()}'}


def watch(c, **overrides):
    body = {
        'label': 'Public VLSI post',
        'url': 'https://www.linkedin.com/posts/public-activity-12345',
        'terms': 'vlsi, timing closure, ASIC, DFT',
        'post_context': 'Public discussion of physical design timing closure.',
        'interval_hours': 12,
    }
    body.update(overrides)
    response = c.post('/api/linkedin-lab/engagement/watches', headers=auth(), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def fake_response(items):
    res = Mock(status_code=200)
    res.json.return_value = items
    return res


def test_status_auth_and_no_auto_post():
    with TestClient(app) as c:
        assert c.get('/api/linkedin-lab/engagement/status').status_code == 401
        res = c.get('/api/linkedin-lab/engagement/status', headers=auth())
        assert res.status_code == 200
        assert res.json()['posting_automated'] is False
        assert res.json()['scan_call_cap_24h'] <= 30


def test_watch_validates_url_and_consent():
    with TestClient(app) as c:
        assert c.post('/api/linkedin-lab/engagement/watches', headers=auth(), json={
            'label':'unsafe', 'url':'https://evil.example/posts/abc',
        }).status_code == 422
        assert c.post('/api/linkedin-lab/engagement/watches', headers=auth(), json={
            'label':'no consent', 'url':'https://www.linkedin.com/posts/some-activity-333',
            'enable_recurring_fetch': True,
        }).status_code == 422
        with patch.object(monitor, '_apify_token', return_value=''):
            assert c.post('/api/linkedin-lab/engagement/watches', headers=auth(), json={
                'label':'needs token', 'url':'https://www.linkedin.com/posts/some-activity-444',
                'enable_recurring_fetch': True, 'consent_to_third_party_paid_fetch': True,
            }).status_code == 503


def test_watch_preview_ingestion_and_duplicate_are_safe():
    with TestClient(app) as c:
        w = watch(c)
        watch_id = w['id']
        url = f'/api/linkedin-lab/engagement/watches/{watch_id}/import-preview'
        data = {'comments': [
            {'author': 'Engineer A', 'text': 'How do you fix ASIC timing closure violations?'},
            {'author': 'Generic', 'text': 'Nice!'},
        ]}
        first = c.post(url, headers=auth(), json=data)
        second = c.post(url, headers=auth(), json=data)
        assert first.status_code == 200 and first.json()['new_items'] == 2
        assert second.status_code == 200 and second.json()['new_items'] == 0
        items = c.get('/api/linkedin-lab/engagement/opportunities', headers=auth()).json()
        scored = next(i for i in items if i['author'] == 'Engineer A')
        assert scored['score'] >= 55
        assert scored['source'] == 'user_supplied'
        assert 'question' in scored['reason'].lower()
        with patch.object(monitor, '_claude', return_value={'text': 'Check setup/hold paths and review the constraints first.', 'model':'test'}) as ai:
            draft = c.post(f'/api/linkedin-lab/engagement/opportunities/{scored["id"]}/draft', headers=auth())
            assert draft.status_code == 200
            assert 'review' in draft.json()['draft'].lower()
            assert ai.call_count == 1
        edit = c.patch(f'/api/linkedin-lab/engagement/opportunities/{scored["id"]}', headers=auth(),
                       json={'state':'reviewed', 'suggested_reply':'Reviewed, manually edited.'})
        assert edit.status_code == 200 and edit.json()['state'] == 'reviewed'


def test_repeated_scan_only_new_comments_and_no_posting():
    with TestClient(app) as c:
        w = watch(c, url='https://www.linkedin.com/posts/public-activity-600')
        rows = [
            {'id':'c1', 'text':'How does agentic AI help VLSI setup timing closure?', 'author':{'name':'Design Engineer'}},
            {'id':'c2', 'text':'Great post', 'author':{'name':'Another Engineer'}},
            {'summary':{'total':2}},
        ]
        with patch.object(monitor, '_apify_token', return_value='fake-token'), \
             patch.object(monitor.requests,'post',return_value=fake_response(rows)) as request:
            endpoint=f'/api/linkedin-lab/engagement/watches/{w["id"]}/scan'
            assert c.post(endpoint, headers=auth(), json={}).status_code == 422
            a = c.post(endpoint,headers=auth(),json={'confirm_paid_fetch':True})
            b = c.post(endpoint,headers=auth(),json={'confirm_paid_fetch':True})
            assert a.status_code == 200 and a.json()['new_items'] == 2
            assert b.status_code == 200 and b.json()['new_items'] == 0
            assert request.call_count == 2
            assert all(call.args[0] == monitor.APIFY_COMMENTS_ENDPOINT for call in request.call_args_list)
            assert all('Cookie' not in call.kwargs['headers'] for call in request.call_args_list)
            assert all(call.kwargs.get('allow_redirects') is False for call in request.call_args_list)



def test_actor_comment_id_prevents_repeated_import_of_edited_text():
    with TestClient(app) as c:
        w = watch(c, url='https://www.linkedin.com/posts/public-activity-608')
        call_1 = fake_response([{'comment_id': 'stable123', 'text':'Original VLSI question?', 'author':{'name':'Engineer'}}])
        call_2 = fake_response([{'comment_id': 'stable123', 'text':'Edited ASIC question?', 'author':{'name':'Engineer'}}])
        with patch.object(monitor, '_apify_token', return_value='fake-token'), \
             patch.object(monitor.requests, 'post', side_effect=[call_1,call_2]):
            endpoint = f'/api/linkedin-lab/engagement/watches/{w["id"]}/scan'
            first = c.post(endpoint, headers=auth(), json={'confirm_paid_fetch':True})
            second = c.post(endpoint, headers=auth(), json={'confirm_paid_fetch':True})
            assert first.json()['new_items'] == 1
            assert second.json()['new_items'] == 0


def test_scan_auto_draft_is_capped_and_review_only():
    with TestClient(app) as c:
        w = watch(c, url='https://www.linkedin.com/posts/public-activity-601', auto_draft=True)
        rows = [{'id':f'i{i}','text': f'How can we fix VLSI timing closure issue {i}?',
                 'author':{'name':f'Engineer {i}'}} for i in range(6)]
        with patch.object(monitor, '_apify_token', return_value='fake-token'), \
             patch.object(monitor.requests,'post',return_value=fake_response(rows)), \
             patch.object(monitor, '_claude',return_value={'text':'Check timing constraints and paths.', 'model':'test'}) as model:
            response = c.post(f'/api/linkedin-lab/engagement/watches/{w["id"]}/scan',
                              headers=auth(),json={'confirm_paid_fetch':True})
            assert response.status_code == 200
            assert response.json()['auto_drafted'] == 2
            assert model.call_count == 2
        items=c.get('/api/linkedin-lab/engagement/opportunities',headers=auth()).json()
        auto=[i for i in items if i['watch_id']==w['id'] and i['state']=='drafted']
        assert len(auto)==2
        assert all(i['suggested_reply'] for i in auto)


def test_cap_blocks_additional_provider_calls():
    with TestClient(app) as c:
        w = watch(c, url='https://www.linkedin.com/posts/public-activity-602')
        with patch.object(monitor, '_max_calls', return_value=0), \
             patch.object(monitor, '_apify_token', return_value='fake-token'), \
             patch.object(monitor.requests, 'post') as request:
            response=c.post(f'/api/linkedin-lab/engagement/watches/{w["id"]}/scan',
                            headers=auth(), json={'confirm_paid_fetch':True})
            assert response.status_code==429
            request.assert_not_called()


def test_provider_failure_recorded_without_fake_data():
    with TestClient(app) as c:
        w=watch(c,url='https://www.linkedin.com/posts/public-activity-603')
        with patch.object(monitor,'_apify_token',return_value='fake-token'), \
             patch.object(monitor.requests,'post',return_value=Mock(status_code=502)):
            r=c.post(f'/api/linkedin-lab/engagement/watches/{w["id"]}/scan',
                     headers=auth(), json={'confirm_paid_fetch':True})
            assert r.status_code==200 and r.json()['status']=='failed'
            assert r.json()['new_items']==0
        logs=c.get('/api/linkedin-lab/engagement/scans',headers=auth()).json()
        assert any(x['watch_id']==w['id'] and x['status']=='failed' for x in logs)


def test_watch_can_be_paused_and_requires_explicit_resume_consent():
    with TestClient(app) as c:
        w=watch(c,url='https://www.linkedin.com/posts/public-activity-604')
        path=f'/api/linkedin-lab/engagement/watches/{w["id"]}'
        with patch.object(monitor,'_apify_token',return_value='fake-token'):
            assert c.patch(path,headers=auth(),json={'enabled':True}).status_code==422
            enabled=c.patch(path,headers=auth(),json={'enabled':True,'confirm_recurring_paid_fetch':True})
            assert enabled.status_code==200 and enabled.json()['enabled']
            paused=c.patch(path,headers=auth(),json={'enabled':False})
            assert paused.status_code==200 and paused.json()['enabled'] is False


def test_scheduler_runs_only_when_opted_in():
    with TestClient(app) as c:
        w=watch(c,url='https://www.linkedin.com/posts/public-activity-605')
        with patch.dict(os.environ, {'ENGAGEMENT_SCHEDULER_ENABLED':'1'}), \
             patch.object(monitor,'_apify_token',return_value='fake-token'), \
             patch.object(monitor,'scan_one') as scanner:
            monitor.scheduler_tick()
            scanner.assert_not_called()
            c.patch(f'/api/linkedin-lab/engagement/watches/{w["id"]}',headers=auth(),
                    json={'enabled':True,'confirm_recurring_paid_fetch':True})
            monitor.scheduler_tick()
            scanner.assert_called_once_with(w['id'],scheduled=True)


def test_reply_never_published_and_no_private_message_routes():
    with TestClient(app) as c:
        paths={r.path for r in app.routes if r.path.startswith('/api/linkedin-lab/engagement')}
        assert not any('publish' in p or 'send-message' in p or 'connection' in p for p in paths)
        assert monitor._classify('This is a random generic reply', 'vlsi, ASIC')[0]<55
        assert monitor._classify('How can we resolve ASIC hold timing failures?', 'ASIC, STA')[0]>=55
