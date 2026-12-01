"""Offline Selected Profiles integration tests; never contact LinkedIn."""
import os
import tempfile
from pathlib import Path

os.environ.setdefault('APP_PASSWORD', 'test-password')
os.environ.setdefault('APP_SECRET', 'test-secret-with-at-least-thirty-two-chars')
os.environ.setdefault('DATABASE_URL', f"sqlite:///{Path(tempfile.gettempdir()) / 'automation-control-test.db'}")

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.db import SessionLocal
from app.main import app
from app.security import Principal, current_user, issue_token
from app.linkedin_lab_networking import NetworkingEvent, ReviewItem, SavedRules
from app.linkedin_selected_profiles import ImportedProfile, parse_csv, linkedin_profile_url


CSV_HEADER = 'profile_url,name,title,experience,location,industry,skills,direction'
URL = 'https://www.linkedin.com/in/test-engineer-123/'
ROW = f'{URL},Test Engineer,Physical Design Engineer,6,Noida,Semiconductors,Innovus|STA,outgoing'


def reset():
    with SessionLocal.begin() as session:
        session.execute(delete(NetworkingEvent))
        session.execute(delete(ReviewItem))
        session.execute(delete(ImportedProfile))
        session.execute(delete(SavedRules))


def headers():
    return {'Authorization': f'Bearer {issue_token()}'}


def rules(**updates):
    result = {
        'enabled': True,
        'job_titles': ['Physical Design Engineer'],
        'industries': ['Semiconductors'],
        'locations': ['Noida'],
        'skills': ['Innovus', 'STA'],
        'experience_min': 3,
        'experience_max': 12,
        'min_score': 60,
        'propose_outgoing': True,
        'propose_incoming': True,
    }
    result.update(updates)
    return result


def test_csv_rejects_untrusted_destinations_and_bad_data():
    for url in (
        'http://www.linkedin.com/in/test-engineer-123/',
        'https://www.linkedin.com.evil.example/in/test-engineer-123/',
        'https://evil.example/in/test-engineer-123/',
        'https://www.linkedin.com:8443/in/test-engineer-123/',
        'https://www.linkedin.com/company/test',
        'https://www.linkedin.com/in/test-engineer-123/#fragment',
    ):
        try:
            linkedin_profile_url(url)
        except ValueError:
            pass
        else:
            raise AssertionError(f'Accepted invalid URL: {url}')
    assert linkedin_profile_url('https://linkedin.com/in/Test-Engineer-123/?trk=abc') == URL
    for data in (
        'profile_url,name\nexample,value',
        CSV_HEADER + '\n' + ROW.replace(',6,', ',unknown,'),
        CSV_HEADER + '\n' + ROW.replace(',outgoing', ',sideways'),
        CSV_HEADER + '\n' + ROW.replace('https://www.linkedin.com', 'https://phishing.example'),
    ):
        try:
            parse_csv(data)
        except ValueError:
            pass
        else:
            raise AssertionError('Invalid CSV accepted')


def test_import_match_review_and_manual_attestation():
    with TestClient(app) as client:
        reset()
        assert client.get('/api/linkedin-lab/networking/profiles').status_code == 401
        save = client.put('/api/linkedin-lab/networking/rules', headers=headers(),
                          json={'expected_version': 0, 'rules': rules()})
        assert save.status_code == 200, save.text
        imported = client.post('/api/linkedin-lab/networking/profiles/import-csv', headers=headers(),
                               json={'csv_text': CSV_HEADER + '\n' + ROW + '\n' + ROW})
        assert imported.status_code == 201, imported.text
        assert imported.json()['new_profiles'] == 1
        assert imported.json()['duplicates'] == 0  # Repeated lines collapse during parsing.
        duplicate = client.post('/api/linkedin-lab/networking/profiles/import-csv', headers=headers(),
                                json={'csv_text': CSV_HEADER + '\n' + ROW})
        assert duplicate.status_code == 201
        assert duplicate.json()['new_profiles'] == 0
        assert duplicate.json()['duplicates'] == 1
        profiles = client.get('/api/linkedin-lab/networking/profiles', headers=headers()).json()['profiles']
        assert len(profiles) == 1 and profiles[0]['source'] == 'user_selected'
        assert profiles[0]['profile_url'] == URL
        matched = client.post('/api/linkedin-lab/networking/match-imported', headers=headers())
        assert matched.status_code == 200, matched.text
        assert matched.json()['matched'] == 1 and matched.json()['new_proposals'] == 1
        assert client.post('/api/linkedin-lab/networking/match-imported', headers=headers()).json()['new_proposals'] == 0
        item = next(i for i in client.get('/api/linkedin-lab/networking/queue', headers=headers()).json()['items'] if i['candidate'].get('source') == 'user_selected')
        assert item['candidate']['profile_url'] == URL
        assert item['status'] == 'pending_review'
        assert client.post(f"/api/linkedin-lab/networking/queue/{item['id']}/mark-manual", headers=headers(), json={'note': 'Sent in LinkedIn'}).status_code == 409
        approved = client.post(f"/api/linkedin-lab/networking/queue/{item['id']}/decision", headers=headers(), json={'decision': 'approve'})
        assert approved.status_code == 200
        completed = client.post(f"/api/linkedin-lab/networking/queue/{item['id']}/mark-manual", headers=headers(), json={'note': 'I performed this action manually in LinkedIn'})
        assert completed.status_code == 200, completed.text
        assert completed.json()['status'] == 'manually_completed_unverified'
        assert completed.json()['provider_verified'] is False
        again = client.post(f"/api/linkedin-lab/networking/queue/{item['id']}/mark-manual", headers=headers(), json={'note': 'Sent in LinkedIn'})
        assert again.status_code == 409


def test_profile_deletion_supersedes_pending_and_rules_versioning():
    with TestClient(app) as client:
        reset()
        assert client.put('/api/linkedin-lab/networking/rules', headers=headers(),
                          json={'expected_version': 0, 'rules': rules()}).status_code == 200
        assert client.post('/api/linkedin-lab/networking/profiles/import-csv', headers=headers(),
                           json={'csv_text': CSV_HEADER + '\n' + ROW}).status_code == 201
        selected = client.get('/api/linkedin-lab/networking/profiles', headers=headers()).json()['profiles'][0]
        client.post('/api/linkedin-lab/networking/match-imported', headers=headers())
        assert client.delete(f"/api/linkedin-lab/networking/profiles/{selected['id']}", headers=headers()).json()['superseded'] == 1
        items = client.get('/api/linkedin-lab/networking/queue', headers=headers()).json()['items']
        assert items[0]['status'] == 'superseded'
        assert client.post(f"/api/linkedin-lab/networking/queue/{items[0]['id']}/decision", headers=headers(), json={'decision': 'approve'}).status_code == 409
        assert client.put('/api/linkedin-lab/networking/rules', headers=headers(), json={'expected_version': 1, 'rules': rules(locations=['Bengaluru'])}).status_code == 200


def test_only_admin_can_import_match_or_mark():
    with TestClient(app) as client:
        reset()
        app.dependency_overrides[current_user] = lambda: Principal('hr', 'hr', frozenset())
        try:
            assert client.get('/api/linkedin-lab/networking/profiles').status_code == 403
            assert client.post('/api/linkedin-lab/networking/profiles/import-csv', json={'csv_text': CSV_HEADER + '\n' + ROW}).status_code == 403
            assert client.post('/api/linkedin-lab/networking/match-imported').status_code == 403
            assert client.post('/api/linkedin-lab/networking/queue/random/mark-manual', json={'note':'did action'}).status_code == 403
        finally:
            app.dependency_overrides.clear()
