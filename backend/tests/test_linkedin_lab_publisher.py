import os
import tempfile
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

os.environ.setdefault('APP_PASSWORD','test-password')
os.environ.setdefault('APP_SECRET','test-secret-with-at-least-thirty-two-chars')
os.environ.setdefault('DATABASE_URL', f'sqlite:///{Path(tempfile.gettempdir()) / "automation-linkedin-publisher-tests.db"}')
from fastapi.testclient import TestClient
from app.main import app
from app.db import SessionLocal, Run, Approval
from app.security import current_user, Principal, issue_token
from app import linkedin_lab_publisher as mod


def make_run(approval='approved', kind='linkedin', state='completed'):
    id = str(uuid4())
    with SessionLocal.begin() as s:
        s.add(Run(id=id, kind=kind, account_id='test', state=state, stage='finalize', request={'topic':'test'}, result={'draft':'Test post','execution_status':'ready_for_manual_action'}))
        s.flush()
        s.add(Approval(id=str(uuid4()),run_id=id,status=approval))
    return id


def test_publish_admin_confirmation_and_no_duplicates():
    with TestClient(app) as client, patch.object(mod,'_token',return_value='TEST_TOKEN'), patch.object(mod,'_fetch_member',return_value={'sub':'testmember','name':'Test Member'}), patch.object(mod,'_send_post',return_value='urn:li:share:12345') as send:
        id=make_run()
        url='/api/linkedin-lab/publisher/publish'
        data={'run_id':id,'confirm_publish':True}
        assert client.post(url,json=data).status_code==401
        app.dependency_overrides[current_user]=lambda: Principal('hr','hr',frozenset())
        try: assert client.post(url,json=data).status_code==403
        finally: app.dependency_overrides.clear()
        auth={'Authorization':f'Bearer {issue_token()}'}
        assert client.post(url,headers=auth,json={**data,'confirm_publish':False}).status_code==422
        result=client.post(url,headers=auth,json=data)
        assert result.status_code==200, result.text
        assert result.json()['post_urn']=='urn:li:share:12345'
        assert client.post(url,headers=auth,json=data).status_code==409
        send.assert_called_once()


def test_non_approved_rejected_without_posting():
    with TestClient(app) as client, patch.object(mod,'_token',return_value='TEST_TOKEN'), patch.object(mod,'_fetch_member',return_value={'sub':'testmember','name':'Test Member'}), patch.object(mod,'_send_post') as send:
        id=make_run(approval='pending')
        result=client.post('/api/linkedin-lab/publisher/publish',headers={'Authorization':f'Bearer {issue_token()}'},json={'run_id':id,'confirm_publish':True})
        assert result.status_code==409
        send.assert_not_called()


def test_uncertain_result_blocks_repeat():
    with TestClient(app) as client, patch.object(mod,'_token',return_value='TEST_TOKEN'), patch.object(mod,'_fetch_member',return_value={'sub':'testmember','name':'Test Member'}), patch.object(mod,'_send_post',side_effect=OSError('test timeout')) as send:
        id=make_run()
        h={'Authorization':f'Bearer {issue_token()}'}
        payload={'run_id':id,'confirm_publish':True}
        assert client.post('/api/linkedin-lab/publisher/publish',headers=h,json=payload).status_code==502
        assert client.post('/api/linkedin-lab/publisher/publish',headers=h,json=payload).status_code==409
        send.assert_called_once()


def test_linkedin_posts_payload_and_headers():
    from unittest.mock import Mock
    import json
    observed = {}
    class FakeResponse:
        status = 201
        headers = {"x-restli-id": "urn:li:share:98765"}
        def __enter__(self): return self
        def __exit__(self, exc_type, exc, tb): return False
    def fake_open(request, timeout):
        observed["request"] = request
        observed["timeout"] = timeout
        return FakeResponse()
    with patch.object(mod, "urlopen", side_effect=fake_open):
        urn = mod._send_post("SYNTHETIC_TOKEN", "testperson", "Test update")
    request = observed["request"]
    assert urn == "urn:li:share:98765"
    assert request.full_url == "https://api.linkedin.com/rest/posts"
    assert request.get_method() == "POST"
    assert request.get_header("Linkedin-version")
    assert request.get_header("X-restli-protocol-version") == "2.0.0"
    body = json.loads(request.data)
    assert body["author"] == "urn:li:person:testperson"
    assert body["commentary"] == "Test update"
    assert body["lifecycleState"] == "PUBLISHED"
