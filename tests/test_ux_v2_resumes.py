from unittest.mock import patch

import pytest
import web_app


@pytest.fixture
def client(tmp_path):
    user = {"id": "resumes-test", "name": "Test", "email": "test@example.invalid"}
    with patch.object(web_app, "USER_SPACES", tmp_path), patch.object(web_app, "get_current_user", return_value=user):
        yield web_app.app.test_client()


def create(client):
    response = client.post('/api/cv/drafts', json={'source': 'uploaded', 'name': 'سيرتي', 'text': 'Summary\nAnalyst\nSkills\nSQL\nExperience\nBuilt reports'})
    assert response.status_code == 201
    return response.json['draft']['id']


def test_list_200(client):
    response = client.get('/app/resumes')
    assert response.status_code == 200
    assert 'لا توجد مسودات' in response.get_data(as_text=True)


def test_create_appears(client):
    draft_id = create(client)
    response = client.get('/app/resumes')
    assert draft_id in response.get_data(as_text=True)
    assert 'سيرتي' in response.get_data(as_text=True)
    assert len(client.get('/api/cv/drafts').json['drafts']) == 1


def test_rename(client):
    draft_id = create(client)
    assert client.patch('/api/cv/drafts/' + draft_id, json={'name': '  '}).status_code == 400
    response = client.patch('/api/cv/drafts/' + draft_id, json={'name': 'جديد'})
    assert response.status_code == 200
    assert 'جديد' in client.get('/app/resumes').get_data(as_text=True)


def test_delete(client):
    draft_id = create(client)
    assert client.delete('/api/cv/drafts/' + draft_id).status_code == 200
    assert client.get('/api/cv/drafts/' + draft_id).status_code == 404


def test_ats(client):
    draft_id = create(client)
    response = client.post('/api/cv/drafts/' + draft_id + '/ats')
    assert response.status_code == 200
    assert 0 <= response.json['score'] <= 100
    assert len(response.json['issues']) == 3


def test_studio_opens_draft_copy(client):
    draft_id = create(client)
    response = client.get('/resume-studio/visual?design=orbit&resume=' + draft_id)
    assert response.status_code == 200
    assert 'إنشاء نسخة وفتحها' in response.get_data(as_text=True)
    from studio_store import StudioStore
    user = {'id': 'resumes-test', 'name': 'Test', 'email': 'test@example.invalid'}
    workspace = web_app.get_user_workspace(user['id'], user['email'], user['name'])[0]
    store = StudioStore(workspace, user['id'])
    assert store.resumes.list() == []
    assert client.post('/api/studio/import-draft/' + draft_id).status_code == 403
    response = client.post('/api/studio/import-draft/' + draft_id, headers={'Origin': 'http://localhost'})
    assert response.status_code == 302
    assert len(store.resumes.list()) == 1
    assert 'resume=' in response.location
    assert client.get(response.location).status_code == 200


def test_create_from_confirmed_profile(client):
    profile = {'name': 'Sara', 'email': 'sara@example.invalid'}
    evidence = [{'id': 'skill-1', 'text': 'SQL reporting'}]
    with patch.object(web_app, '_cv_workflow_context', return_value=(profile, evidence)):
        response = client.post('/api/cv/drafts', json={'source': 'profile'})
    assert response.status_code == 201
    assert 'SQL reporting' in response.json['draft']['body_markdown']
    assert response.json['draft']['source'] == 'generated'


def test_draft_evaluates_with_its_text(client):
    create(client)
    assert client.get('/app/jobs?format=json').json['has_cv'] is True
    with patch.object(web_app, 'evaluate_job_match', wraps=web_app.evaluate_job_match) as evaluate:
        response = client.post('/api/evaluate', json={'v2': True, 'semantic': False, 'job': {'title': 'Analyst', 'skills': ['sql']}})
    assert response.status_code == 200 and response.json['score'] is not None
    assert 'sql' in evaluate.call_args.args[4]['skills']
    assert client.get('/api/cv').json.get('has_cv') is False


def test_create_for_selected_job(client):
    job = {'id': 'job-1', 'title': 'Analyst', 'company': 'Acme'}
    profile = {'name': 'Sara', 'email': 'sara@example.invalid'}
    evidence = [{'id': 'skill-1', 'text': 'SQL reporting'}]
    with patch.object(web_app, '_v2_corpus_jobs', return_value=([job], {})), patch.object(web_app, '_cv_workflow_context', return_value=(profile, evidence)):
        response = client.post('/api/cv/drafts', json={'source': 'profile', 'job_id': 'job-1'})
    assert response.status_code == 201
    draft = response.json['draft']
    assert draft['source_job'] == job
    assert 'Analyst' in draft['name'] and 'Acme' in draft['name']
    assert 'Analyst' in client.get('/app/resumes').get_data(as_text=True)
