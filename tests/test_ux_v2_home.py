from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import web_app


def test_next_step_priority_and_applied_choices():
    user = {'id': 'home-test', 'email': 'test@example.com', 'name': 'Test'}
    prefs = MagicMock()
    prefs.bookmarks.return_value = []
    library = MagicMock()
    library.listing.return_value = {'cvs': []}
    tracker = MagicMock()
    tracker.snapshot.return_value = ([], '')
    career = MagicMock()
    career.get_active_roadmap.return_value = None
    choices = MagicMock()
    choices.list.return_value = [{'id': 'a', 'status': 'accepted'}]
    drafts = MagicMock()
    drafts.list.return_value = []
    with patch.object(web_app, '_preference_store', return_value=prefs), \
         patch.object(web_app, '_cv_library', return_value=library), \
         patch.object(web_app, 'get_user_workspace', return_value=(None, None, None)), \
         patch.object(web_app, 'TrackerStore', return_value=tracker), \
         patch.object(web_app, '_career_store', return_value=career), \
         patch.object(web_app, '_recommendation_choices', return_value=choices), \
         patch.object(web_app, '_cv_draft_store', return_value=drafts):
        assert web_app._v2_home_data(user)['step'][0] == 'ارفع سيرتك'
        library.listing.return_value = {'cvs': [{'id': 'cv'}]}
        assert web_app._v2_home_data(user)['step'][0] == 'قيّم وظيفة'
        old = (datetime.now(timezone.utc) - timedelta(days=4)).isoformat()
        tracker.snapshot.return_value = ([{'status': 'drafted', 'drafted_at': old, 'fit_rating': 'Good Fit'}], '')
        assert web_app._v2_home_data(user)['step'][0] == 'تابع طلبك'
        tracker.snapshot.return_value = ([{'status': 'applied', 'fit_rating': 'Good Fit'}], '')
        assert web_app._v2_home_data(user)['step'][0] == 'طبّق توصية'
        drafts.list.return_value = [{'id': 'd', 'target_pathway': 'market_recommendations'}]
        drafts.get.return_value = {'recommendation_basis': {'accepted_selection_ids': ['a']}}
        assert web_app._v2_home_data(user)['step'][0] == 'ابحث عن فرص جديدة'
