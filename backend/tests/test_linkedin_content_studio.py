"""Content Studio tests: no live Claude, Apify or LinkedIn calls."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch, Mock

os.environ.setdefault('APP_PASSWORD', 'test-password')
os.environ.setdefault('APP_SECRET', 'test-secret-with-at-least-thirty-two-chars')
os.environ.setdefault('DATABASE_URL', f'sqlite:///{Path(tempfile.gettempdir()) / "automation-content-studio-tests.db"}')

from fastapi.testclient import TestClient
from app.main import app
from app.db import SessionLocal, Run, Approval, Audit
from app.security import issue_token
from app.service import decide_approval, run_once
from app import linkedin_content_studio as studio


def auth():
    return {'Authorization': f'Bearer {issue_token()}'}


def test_requires_auth_and_no_phantom_capabilities():
    with TestClient(app) as c:
        assert c.get('/api/linkedin-lab/content/status').status_code == 401
        d=c.get('/api/linkedin-lab/content/status', headers=auth())
        assert d.status_code == 200
        assert d.json()['private_messages_supported'] is False
        assert d.json()['posting_mode'] == 'existing_approval_and_official_linkedin_publisher'


def test_generation_and_no_publish_calls():
    with TestClient(app) as c, patch.object(studio, '_claude', return_value={'text':'A grounded post #VLSI', 'model':'test-model'}) as model:
        response=c.post('/api/linkedin-lab/content/generate', headers=auth(),json={'topic':'AI for timing closure'})
        assert response.status_code == 200, response.text
        assert response.json()['draft']=='A grounded post #VLSI'
        assert response.json()['status']=='draft_only'
        assert model.call_count==1
        assert c.post('/api/linkedin-lab/content/generate', headers=auth(),json={'topic':'x'}).status_code == 422


def test_plan_and_comment_reply_draft_only():
    with TestClient(app) as c, patch.object(studio,'_claude',return_value={'text':'Day 1: Intro', 'model':'synthetic'}):
        plan=c.post('/api/linkedin-lab/content/plan', headers=auth(),json={'theme':'Physical design engineering'})
        assert plan.status_code==200 and plan.json()['status']=='planning_only'
        resp=c.post('/api/linkedin-lab/content/comment-reply', headers=auth(), json={
            'post_text':'A public post about setup and hold constraints in physical design.',
            'comment_text':'How would you debug hold failures in a busy block?'
        })
        assert resp.status_code==200
        assert resp.json()['status']=='draft_only_no_comment_publish'


def test_analysis_requires_source_and_never_invents_metrics():
    with TestClient(app) as c, patch.object(studio,'_claude',return_value={'text':'No engagement metrics supplied', 'model':'synthetic'}) as model:
        assert c.post('/api/linkedin-lab/content/analyze', headers=auth(),json={'post_text':'x'}).status_code==422
        r=c.post('/api/linkedin-lab/content/analyze', headers=auth(),json={
            'post_text':'How AI can speed up VLSI project review in engineering teams.'
        })
        assert r.status_code==200 and r.json()['basis']=='user_supplied_public_content'
        prompt=model.call_args.args[0]
        assert 'Do not infer private messages' in prompt


def test_queues_real_approval_and_publisher_eligibility():
    with TestClient(app) as c:
        r=c.post('/api/linkedin-lab/content/queue', headers=auth(), json={
            'topic':'CTS and timing closure',
            'draft':'Practical insights on clock tree design. #VLSI',
        })
        assert r.status_code==201, r.text
        run_id=r.json()['run_id']
        assert r.json()['publish_attempted'] is False
        with SessionLocal() as s:
            run=s.get(Run, run_id)
            assert run.kind=='linkedin' and run.state=='pending_approval'
            a=s.query(Approval).filter(Approval.run_id==run_id).one()
            assert a.status=='pending'
            assert s.query(Audit).filter(Audit.run_id==run_id).count()==1
        eligible=c.get('/api/linkedin-lab/publisher/eligible',headers=auth())
        assert not any(i['run_id']==run_id for i in eligible.json()['items'])
        # Explicit reviewer decision → existing finalize worker → existing Publisher.
        decide_approval(run_id,'approved','reviewed','Reviewed post #VLSI','admin')
        assert run_once() is True
        with SessionLocal() as s:
            run=s.get(Run,run_id)
            assert run.state=='completed'
        eligible=c.get('/api/linkedin-lab/publisher/eligible',headers=auth())
        post=next(i for i in eligible.json()['items'] if i['run_id']==run_id)
        assert post['draft']=='Reviewed post #VLSI'
        assert post['publish_status']=='not_published'


def test_fetched_url_policy_and_explicit_consent():
    with TestClient(app) as c:
        url='/api/linkedin-lab/content/fetch-public'
        assert c.post(url, headers=auth(), json={'url':'https://evil.com/posts/x','confirm_paid_fetch':True}).status_code==422
        assert c.post(url, headers=auth(), json={'url':'http://www.linkedin.com/posts/x','confirm_paid_fetch':True}).status_code==422
        assert c.post(url, headers=auth(), json={'url':'https://www.linkedin.com/in/example','confirm_paid_fetch':True}).status_code==422
        assert c.post(url, headers=auth(), json={'url':'https://www.linkedin.com/posts/test-activity-123','confirm_paid_fetch':False}).status_code==422
        with patch.dict(os.environ, {'APIFY_TOKEN':''}):
            assert c.post(url, headers=auth(), json={'url':'https://www.linkedin.com/posts/test-activity-123','confirm_paid_fetch':True}).status_code==503


def test_apify_fetch_only_public_post_without_cookies():
    response=Mock(status_code=200)
    response.json.return_value=[{'post':{'text':'One public post about improving verification quality.'},'author':{'name':'Test Author'}}]
    with TestClient(app) as c, patch.dict(os.environ, {'APIFY_TOKEN':'SYNTHETIC_TEST_TOKEN'}), patch.object(studio.requests,'post',return_value=response) as req:
        r=c.post('/api/linkedin-lab/content/fetch-public',headers=auth(),json={'url':'https://www.linkedin.com/posts/test-activity-123?utm_source=tracking','confirm_paid_fetch':True})
        assert r.status_code==200, r.text
        assert r.json()['comments_included'] is False
        assert r.json()['author']=='Test Author'
        args,kwargs=req.call_args
        assert args[0]==studio.APIFY_ENDPOINT
        assert kwargs['json']=={'post_urls':['https://www.linkedin.com/posts/test-activity-123']}
        assert 'Cookie' not in kwargs['headers']


def test_oversized_post_never_queued_for_publishing():
    with TestClient(app) as c, patch.object(studio,'_claude',return_value={'text':'z'*3001,'model':'synthetic'}):
        r=c.post('/api/linkedin-lab/content/generate',headers=auth(),json={'topic':'Physical design'})
        assert r.status_code==422
    with TestClient(app) as c:
        assert c.post('/api/linkedin-lab/content/queue',headers=auth(),json={'topic':'Physical design','draft':'x'*3001}).status_code==422


def test_two_paid_public_actor_calls_require_separate_consent():
    with TestClient(app) as c, patch.dict(os.environ, {'APIFY_TOKEN': 'SYNTHETIC_TEST_TOKEN'}), patch.object(studio.requests, 'post') as req:
        url='/api/linkedin-lab/content/fetch-public'
        bad=c.post(url, headers=auth(), json={
            'url':'https://www.linkedin.com/posts/test-activity-123',
            'confirm_paid_fetch':True,
            'include_public_comments':True,
            'confirm_second_paid_fetch':False,
        })
        assert bad.status_code==422
        req.assert_not_called()


def test_apify_comment_fetch_flattens_public_replies():
    post_response=Mock(status_code=200)
    post_response.json.return_value=[{'post':{'text':'Public post about practical synthesis constraints.'}}]
    comments_response=Mock(status_code=200)
    comments_response.json.return_value=[
        {'text':'First public question', 'author': {'name':'Engineer A'},
         'replies':[{'text':'A public reply', 'author':{'name':'Engineer B'}}]},
        {'summary': {'total':100}},
    ]
    with TestClient(app) as c, patch.dict(os.environ, {'APIFY_TOKEN':'SYNTHETIC_TEST_TOKEN'}), \
         patch.object(studio.requests,'post',side_effect=[post_response,comments_response]) as request:
        r=c.post('/api/linkedin-lab/content/fetch-public',headers=auth(),json={
            'url':'https://www.linkedin.com/posts/test-activity-123',
            'confirm_paid_fetch': True, 'include_public_comments': True,
            'confirm_second_paid_fetch': True,
        })
        assert r.status_code==200, r.text
        assert r.json()['comments_included'] is True
        assert 'Engineer A: First public question' in r.json()['comment_text']
        assert 'Engineer B: A public reply' in r.json()['comment_text']
        assert request.call_count==2
        assert request.call_args_list[1].args[0]==studio.APIFY_COMMENTS_ENDPOINT
        assert request.call_args_list[1].kwargs['json']['limit']==20
