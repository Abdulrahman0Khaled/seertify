from pathlib import Path
from unittest.mock import patch

import pytest

import web_app
from market_insights import MarketCorpus


@pytest.fixture(scope='module')
def career(tmp_path_factory):
    root = tmp_path_factory.mktemp('career-v2')
    user = {'id': 'career-v2-fixture', 'name': 'Test', 'email': 'career-v2@example.com'}
    corpus = MarketCorpus(root / 'market.sqlite3')
    corpus.record_jobs([{'id': str(i), 'title': 'Data Analyst', 'company': f'Example {i}',
                         'location': 'Copenhagen', 'description': 'Python and SQL required. Docker required.',
                         'skills': ['python', 'sql', 'docker'], 'url': f'https://example.com/{i}',
                         'portal': 'freehire'} for i in range(3)], source='freehire')
    with patch.object(web_app, 'USER_SPACES', root), patch.object(web_app, '_HUB_CACHE_DIR', root / 'cache'), \
         patch.object(web_app, '_market_corpus', return_value=corpus), \
         patch.object(web_app, 'get_current_user', return_value=user):
        web_app._HUB_CACHE.pop(user['id'], None)
        web_app.save_profile(user, {'title': 'Data Analyst', 'target_roles': ['Data Analyst'], 'skills': ['python']})
        yield web_app.app.test_client()
        web_app._HUB_CACHE.pop(user['id'], None)


@pytest.mark.parametrize('tab', ['overview', 'skills', 'roadmap', 'paths', 'market', 'salary'])
def test_tab_page(career, tab):
    response = career.get('/app/career?tab=' + tab)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert f'data-tab="{tab}"' in html
    assert 'جارٍ تحميل بيانات المسار' in html
    assert f'href="?tab={tab}" aria-current="page"' in html


def test_real_hub_and_saved_milestone(career):
    data = career.get('/api/career/hub').get_json()
    assert data['success'] and data['readiness']['readiness_score'] is not None
    assert data['gaps']['top_priority_gaps']
    assert data['pathways'] and data['roadmap']['milestones']
    task = data['roadmap']['milestones'][0]
    result = career.post('/api/career/roadmap/milestones/' + task['id'] + '/status', json={'status': 'completed'})
    assert result.status_code == 200
    saved = career.get('/api/career/roadmap').get_json()['roadmap']
    assert next(m for m in saved['milestones'] if m['id'] == task['id'])['status'] == 'completed'
    refreshed = career.get('/api/career/hub').get_json()
    assert next(m for m in refreshed['roadmap']['milestones'] if m['id'] == task['id'])['status'] == 'completed'
    print(f"overview readiness={data['readiness']['readiness_score']} gaps={len(data['gaps']['top_priority_gaps'])}; roadmap tasks={len(saved['milestones'])}; paths={len(data['pathways'])}")


def test_market_and_add_to_plan(career):
    data = career.post('/api/market/insights', json={}).get_json()
    report = data['report']
    assert report['sample']['jobs'] == 3
    missing = next(s for s in report['skill_demand'] if s['not_evidenced'])
    result = career.post('/api/recommendations/choices', json={'kind': 'skill', 'name': missing['skill'],
        'status': 'accepted', 'cv_id': data['cv_id'], 'positions': report['sample']['positions'],
        'locations': report['sample']['locations'], 'days': report['sample']['days']})
    assert result.status_code == 200
    assert any(x['name'] == missing['skill'] and x['status'] == 'accepted' for x in career.get('/api/recommendations/choices').get_json()['items'])
    print(f"skills={len(report['skill_demand'])}; market jobs={report['sample']['jobs']} roles={len(report['sample']['matched_positions'])}")


def test_simulation_and_salary(career):
    response = career.post('/api/career/simulate-role', json={'target_role': 'Data Scientist'})
    assert response.status_code == 200
    assert response.get_json()['simulation']['readiness_score'] is not None
    salary = career.get('/api/salary?company=Novo%20Nordisk')
    assert salary.status_code == 200
    match = salary.get_json()['matches'][0]
    assert match['categories']['all_employees']['index'] == 112.5
    print(f"simulation readiness={response.get_json()['simulation']['readiness_score']}; salary categories={len(match['categories'])}, index=112.5; salary range unavailable in source")
