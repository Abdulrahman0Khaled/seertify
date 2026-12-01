from unittest.mock import patch

import pytest
import web_app


@pytest.fixture
def clients(tmp_path):
    current = {'id': 'applications-a', 'name': 'A', 'email': 'a@example.invalid'}
    with patch.object(web_app, 'USER_SPACES', tmp_path), patch.object(web_app, 'get_current_user', side_effect=lambda: current):
        yield web_app.app.test_client(), current


def add(client):
    response = client.post('/api/tracker', json={'company': 'Example', 'role': 'Engineer', 'source': 'https://example.com/job', 'channel': 'portal', 'notes': 'Note'})
    assert response.status_code == 200
    return client.get('/api/tracker').json['applications'][0]['_id']


def test_add_and_appear(clients):
    client, _ = clients
    index = add(client)
    assert client.get('/api/tracker').json['applications'][0]['company'] == 'Example'
    assert client.get(f'/app/applications/{index}').status_code == 200
    assert client.get('/app/applications').status_code == 200


def test_change_status_and_read(clients):
    client, _ = clients
    index = add(client)
    assert client.put(f'/api/tracker/{index}', json={'status': 'interview'}).status_code == 200
    assert client.get('/api/tracker').json['applications'][0]['status'] == 'interview'


def test_delete_and_404(clients):
    client, _ = clients
    index = add(client)
    assert client.delete(f'/api/tracker/{index}').status_code == 200
    assert client.get(f'/app/applications/{index}').status_code == 404
    assert client.put(f'/api/tracker/{index}', json={'status': 'offer'}).status_code == 404


def test_other_user_cannot_access_or_edit(clients):
    client, current = clients
    index = add(client)
    current.update(id='applications-b', name='B', email='b@example.invalid')
    assert client.get('/api/tracker').json['applications'] == []
    assert client.get(f'/app/applications/{index}').status_code == 404
    assert client.put(f'/api/tracker/{index}', json={'status': 'offer'}).status_code == 404
    assert client.delete(f'/api/tracker/{index}').status_code == 404
    current.update(id='applications-a', name='A', email='a@example.invalid')
    assert client.get('/api/tracker').json['applications'][0]['status'] == 'drafted'


def test_job_application_fields_persist(clients):
    client, _ = clients
    result = client.post('/api/tracker', json={'company': 'Acme', 'role': 'Analyst',
        'job_id': '123', 'channel': 'Jobbank', 'source': 'https://example.com/jobs/123',
        'notes': '', 'status': 'drafted'})
    assert result.status_code == 200
    row = client.get('/api/tracker').json['applications'][0]
    assert (row['channel'], row['source'], row['notes'], row['status']) == (
        'Jobbank', 'https://example.com/jobs/123', '', 'drafted')
