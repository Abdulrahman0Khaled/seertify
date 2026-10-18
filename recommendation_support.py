"""Transparent, sample-scoped recommendation support. No provider calls or candidate claims."""
from collections import Counter
from datetime import timedelta

POLICY_VERSION = 'observed-support-v1'


def catalog_support():
    return {'source': 'catalog_reference', 'level': 'unobserved', 'supporting_jobs': 0,
            'sample_jobs': 0, 'percent': None, 'company_count': 0, 'title_count': 0,
            'titles': [], 'portals': [], 'examples': [], 'eligible_for_cv_targeting': False,
            'reasons': ['No observed posting evidence is attached; this is a role reference.'],
            'policy_version': POLICY_VERSION}


def summarize_support(observations, denominator, now):
    """Count each deduplicated, non-negated posting once. Strength is not probability."""
    positive = [item for item in observations if item['classification'] != 'not_required']
    titles = Counter(item['title'].strip().casefold() for item in positive)
    title_names = {item['title'].strip().casefold(): item['title'] for item in positive}
    companies = {item['company'].strip().casefold() for item in positive if item.get('company', '').strip()}
    portals = Counter(portal for item in positive for portal in set(item.get('portals', [])))
    dated = [item for item in positive if item.get('posted_at')]
    recent = sum((item.get('posted_at') or item.get('last_seen', '')) >= (now - timedelta(days=30)).isoformat() for item in positive)
    complete = sum(bool(item.get('has_description')) and not item.get('description_truncated') for item in positive)
    count = len(positive)
    eligible = count >= 3 and denominator >= 5 and len(companies) >= 2
    strong = eligible and count >= 10 and denominator >= 20 and len(companies) >= 4 and len(titles) >= 2 and complete >= .8 * count and len(dated) >= .5 * count
    level = 'strong' if strong else 'moderate' if eligible else 'limited'
    reasons = []
    if count < 3: reasons.append('Fewer than three independent postings support this requirement.')
    if denominator < 5: reasons.append('The matching sample contains fewer than five postings.')
    if len(companies) < 2: reasons.append('Evidence does not span two named employers.')
    if len(dated) < .5 * count: reasons.append('Publication dates are mostly unknown; observation dates do not prove publication recency.')
    if complete < .8 * count: reasons.append('Some supporting descriptions are missing or shortened.')
    if not reasons: reasons.append('Repeated across multiple postings and employers within the selected sample.')
    return {'source': 'observed_postings', 'level': level, 'supporting_jobs': count,
            'sample_jobs': denominator, 'percent': round(100 * count / denominator, 1) if denominator else 0,
            'company_count': len(companies), 'title_count': len(titles),
            'titles': [{'title': title_names[key], 'jobs': value} for key, value in titles.most_common(30)],
            'portals': [{'portal': key, 'jobs': value} for key, value in sorted(portals.items())],
            'required_jobs': sum(item['classification'] == 'required' for item in positive),
            'preferred_jobs': sum(item['classification'] == 'preferred' for item in positive),
            'unspecified_jobs': sum(item['classification'] == 'unspecified' for item in positive),
            'negated_jobs': len(observations) - count, 'known_publication_dates': len(dated),
            'complete_descriptions': complete, 'observed_or_published_last_30_days': recent,
            'first_observed': min((item['first_seen'] for item in positive), default=None),
            'last_observed': max((item['last_seen'] for item in positive), default=None),
            'examples': positive[:5], 'eligible_for_cv_targeting': eligible,
            'reasons': reasons, 'policy_version': POLICY_VERSION}


def draft_priorities(report):
    """Only repeated observed requirements can drive a market-targeted CV."""
    priorities = []
    for kind, field in [('skill', 'skill'), ('certification', 'certification')]:
        for row in report.get('skill_demand' if kind == 'skill' else 'certification_demand', []):
            support = row.get('support') or catalog_support()
            if not support.get('eligible_for_cv_targeting'):
                continue
            priorities.append({'kind': kind, 'name': row[field], 'support': support,
                               'candidate_recorded': row.get('not_evidenced') is False})
    return sorted(priorities, key=lambda item: (-item['support'].get('required_jobs', 0), -item['support']['supporting_jobs'], item['name']))[:16]
