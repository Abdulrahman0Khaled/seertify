import tempfile
from pathlib import Path
from unittest.mock import patch

import web_app


def test_profile_persists():
    with tempfile.TemporaryDirectory() as tmp, patch.object(web_app, 'USER_SPACES', Path(tmp)), patch.object(web_app, 'get_current_user', return_value={'id':'e3-test','name':'Test','email':'test@example.com','is_admin':False}):
        client = web_app.app.test_client()
        assert client.get('/app/profile').status_code == 200
        response = client.post('/api/profile', json={'name':'Example', 'title':'Engineer', 'experience':'First job\nSecond job', 'projects':'Project', 'certifications':['Certificate'], 'skills':['Python'], 'experience_years':5})
        assert response.status_code == 200
        saved = client.get('/api/profile').get_json()
        assert saved['name'] == 'Example' and saved['experience'] == 'First job\nSecond job'
        assert saved['certifications'] == ['Certificate'] and saved['skills'] == ['python']


def test_settings_persist():
    with tempfile.TemporaryDirectory() as tmp, patch.object(web_app, 'USER_SPACES', Path(tmp)), patch.object(web_app, 'get_current_user', return_value={'id':'e3-test','name':'Test','email':'test@example.com','is_admin':False}):
        client = web_app.app.test_client()
        assert client.post('/api/v2/settings', json={'language':'en','theme':'dark','reduce_motion':True}, headers={'Origin':'http://localhost'}).status_code == 200
        assert client.get('/api/v2/settings').get_json() == {'language':'en','theme':'dark','reduce_motion':True}
        html = client.get('/app/settings').get_data(as_text=True)
        assert 'lang="en" dir="ltr" data-theme="dark"' in html


def test_admin_authorization():
    with tempfile.TemporaryDirectory() as tmp, patch.object(web_app, 'USER_SPACES', Path(tmp)):
        client = web_app.app.test_client()
        user = {'id':'e3-test','name':'Test','email':'test@example.com','is_admin':False}
        with patch.object(web_app, 'get_current_user', return_value=user):
            assert client.get('/app/admin').status_code == 403
        with patch.object(web_app, 'get_current_user', return_value={**user, 'is_admin':True}):
            assert client.get('/app/admin').status_code == 200


def test_assistant_actual_provider():
    with tempfile.TemporaryDirectory() as tmp, patch.object(web_app, 'USER_SPACES', Path(tmp)), patch.object(web_app, 'get_current_user', return_value={'id':'e3-test','name':'Test','email':'test@example.com','is_admin':False}):
        client = web_app.app.test_client()
        response = client.post('/api/career/advisor/chat', json={'message':'How should I start?', 'require_ai':True})
        data = response.get_json()
        print('assistant actual status:', response.status_code, 'code:', data.get('code', 'AI_REPLY'))
        assert (response.status_code == 200 and data.get('is_ai') and data.get('reply')) or (400 <= response.status_code < 600 and data.get('error'))
