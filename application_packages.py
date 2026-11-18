"""Immutable, local application bundles pinned to one confirmed CV revision."""
import copy
import difflib
import hashlib
import io
import json
import re
import secrets
import zipfile
from pathlib import Path

from cv_library import CVLibraryError
from resume_documents import DocumentError, render_document
from resume_fact_guard import professional_fact_blockers
from resume_intelligence import tailor_document
from resume_model import validate_resume


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)


def build_documents(source, job):
    source = validate_resume(source)
    blockers = professional_fact_blockers(source)
    if blockers:
        raise CVLibraryError('Confirmed facts failed verification: ' + encoded(blockers), 422, 'FACT_VALIDATION_FAILED')
    resume, changes = tailor_document(source, job)
    # The only candidate assertions in the letter are verbatim confirmed excerpts.
    ar = source['language'] == 'ar'
    excerpts = [source['basics']['summary']]
    for work in resume['work'][:2]:
        excerpts.extend([work['summary'], *work['highlights'][:2]])
    excerpts = [x for x in excerpts if x]
    if not excerpts:
        excerpts = [x['name'] for x in source['skills'] if x['name']]
    opening = (f"أتقدم لوظيفة {job['title']} لدى {job['company']}." if ar else
               f"I am applying for {job['title']} at {job['company']}.")
    # Keep complete excerpts only; truncation can remove qualifications/negation.
    bounded = []
    remaining = 4500
    for excerpt in excerpts:
        if len(excerpt) <= remaining:
            bounded.append(excerpt)
            remaining -= len(excerpt) + 2
    body = '\n\n'.join([('إلى مسؤول التوظيف،' if ar else 'Dear Hiring Manager,'), opening,
        ('من سيرتي المؤكدة:' if ar else 'From my confirmed resume:'), *bounded,
        ('شكراً للنظر في طلبي.' if ar else 'Thank you for considering my application.')])
    letter = validate_resume({'language': source['language'], 'basics': {
        **{k: source['basics'][k] for k in ('name', 'email', 'phone')}, 'summary': body},
        'section_order': ['summary']})
    return resume, letter, changes


class ApplicationPackages:
    def __init__(self, workspace):
        self.directory = Path(workspace) / 'application_packages'
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    def create(self, cv, job):
        if (cv.get('confirmation_status') != 'confirmed' or cv.get('needs_reconfirmation') or
                cv.get('confirmed_revision') != cv.get('revision', 1) or not cv.get('confirmed_document')):
            raise CVLibraryError('Review and confirm this CV revision first.', 422, 'CV_CONFIRMATION_REQUIRED')
        source = copy.deepcopy(cv['confirmed_document'])
        resume, letter, changes = build_documents(source, job)
        item = {'id': secrets.token_hex(16), 'job_id': job['job_id'], 'cv_id': cv['id'],
                'cv_revision': cv['confirmed_revision'], 'facts_sha256': hashlib.sha256(encoded(source).encode()).hexdigest(),
                'job': copy.deepcopy(job), 'confirmed_facts': source, 'resume': resume,
                'cover_letter': letter, 'changes': changes,
                'diff': ''.join(difflib.unified_diff(encoded(validate_resume(source)).splitlines(True),
                    encoded(resume).splitlines(True), fromfile='confirmed_cv', tofile='tailored_cv')),
                'cover_letter_diff': ''.join(difflib.unified_diff([], encoded(letter).splitlines(True),
                    fromfile='empty_letter', tofile='cover_letter'))}
        path = self.directory / (item['id'] + '.json')
        with path.open('x', encoding='utf-8') as stream:
            path.chmod(0o600)
            json.dump(item, stream, ensure_ascii=False)
        return item

    def get(self, package_id):
        if not isinstance(package_id, str) or not re.fullmatch('[a-f0-9]{32}', package_id):
            raise CVLibraryError('Invalid application package identifier.')
        path = self.directory / (package_id + '.json')
        if not path.is_file():
            raise CVLibraryError('Application package not found.', 404, 'PACKAGE_NOT_FOUND')
        return json.loads(path.read_text(encoding='utf-8'))

    def export(self, package_id, fmt='docx'):
        item = self.get(package_id)
        resume, letter, _ = build_documents(item['confirmed_facts'], item['job'])
        if (item['facts_sha256'] != hashlib.sha256(encoded(item['confirmed_facts']).encode()).hexdigest() or
                resume != item['resume'] or letter != item['cover_letter']):
            raise CVLibraryError('Package contains changes outside confirmed facts.', 422, 'UNSUPPORTED_CLAIM')
        if fmt not in {'docx', 'pdf', 'txt', 'html', 'md', 'json'}:
            raise CVLibraryError('Unsupported export format.')
        outputs = {}
        for name, document in [('resume', resume), ('cover_letter', letter)]:
            try:
                result = render_document(document, format=fmt)
            except DocumentError as exc:
                raise CVLibraryError(f'{name}: {exc}', 422, exc.code) from exc
            validation = result['validation']
            if validation['status'] not in {'valid', 'valid_with_warnings'} or validation.get('issues'):
                raise CVLibraryError(name + ': ' + encoded(validation.get('issues', [])), 422, 'EXPORT_VALIDATION_FAILED')
            outputs[name] = result
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as bundle:
            for name, result in outputs.items():
                bundle.writestr(name + '.' + fmt, result['blob'])
            bundle.writestr('diff.txt', item['diff'] + '\n' + item['cover_letter_diff'])
            bundle.writestr('manifest.json', encoded({k: item[k] for k in
                ('id', 'job_id', 'cv_id', 'cv_revision', 'facts_sha256')}))
        return stream.getvalue()
