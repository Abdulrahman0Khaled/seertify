"""Authenticated application bundles and user Telegram subscription routes."""
import io
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request, send_file
from application_packages import ApplicationPackages
from cv_library import CVLibraryError
from user_job_digest import archive_jobs
from telegram_alerts import TelegramDeliveryError


def register_application_features(app, *, login_required, workspace, library, archive, digest, tracker):
    bp = Blueprint('application_features', __name__)

    @bp.before_request
    def same_origin():
        origin = request.headers.get('Origin')
        if request.method not in {'GET', 'HEAD', 'OPTIONS'} and (
                request.headers.get('Sec-Fetch-Site') == 'cross-site' or
                (origin and urlsplit(origin).netloc != request.host)):
            return jsonify(error='Cross-site requests are not allowed.'), 403

    @bp.after_request
    def private(response):
        response.headers['Cache-Control'] = 'no-store, private'
        return response

    @bp.errorhandler(TelegramDeliveryError)
    def transport_error(error):
        return jsonify(error='تعذر الاتصال بتيليجرام.', code='TELEGRAM_UNAVAILABLE'), 503

    @bp.post('/api/application-packages')
    @login_required
    def create(user):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not all(isinstance(data.get(k), str) and data[k] for k in ('job_id', 'cv_id')):
            raise CVLibraryError('job_id and cv_id are required.')
        cv = library(user).get(data['cv_id'])
        job = archive_jobs(archive(), data['job_id'])
        if not job:
            raise CVLibraryError('Archived job not found.', 404, 'JOB_NOT_FOUND')
        item = ApplicationPackages(workspace(user)).create(cv, job)
        return jsonify(package=item, export_url='/api/application-packages/' + item['id'] + '/export'), 201

    @bp.get('/api/application-packages/<package_id>/export')
    @login_required
    def export(user, package_id):
        blob = ApplicationPackages(workspace(user)).export(package_id, request.args.get('format', 'docx'))
        return send_file(io.BytesIO(blob), mimetype='application/zip', as_attachment=True,
                         download_name='application-' + package_id + '.zip')

    @bp.post('/api/tracker/<int:index>/submit')
    @login_required
    def submit(user, index):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise CVLibraryError('Submission fields must be an object.')
        item = tracker(user).update(index, {'status': 'submitted', **(
            {'submitted_at': data['submitted_at']} if 'submitted_at' in data else {})}, request.headers.get('If-Match'))
        return jsonify(success=True, application=item)

    @bp.route('/api/telegram-digest', methods=['GET', 'DELETE'])
    @login_required
    def subscription(user):
        service = digest()
        return jsonify(service.unsubscribe(user['id']) if request.method == 'DELETE' else service.status(user['id']))

    @bp.post('/api/telegram-digest/link')
    @login_required
    def link(user):
        return jsonify(digest().begin_link(user['id']))

    @bp.post('/api/telegram-digest/confirm')
    @login_required
    def confirm(user):
        try:
            return jsonify(digest().complete_link(user['id']))
        except ValueError as exc:
            return jsonify(error=str(exc)), 422

    app.register_blueprint(bp)
