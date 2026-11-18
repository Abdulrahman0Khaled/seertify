#!/usr/bin/env python3
"""Daily user digest entry point. Never sends owner/marketing alerts."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    import web_app
    from user_job_digest import archive_jobs
    service = web_app._user_job_digest()
    def profile_for(user_id):
        user = {'id': user_id, 'email': '', 'name': ''}
        profile = web_app._candidate_context(user)
        return profile if profile.get('cv_revision') is not None else {}
    print(service.deliver(archive_jobs(web_app._job_archive()), profile_for,
        eligible=lambda job, profile: 'FAIL' not in web_app._local_gates(job, profile).values()))


if __name__ == '__main__':
    main()
