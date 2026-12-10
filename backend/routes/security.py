from flask import Blueprint, current_app, request, jsonify

security_bp = Blueprint('security', __name__)


@security_bp.route('/csp-report', methods=['POST'])
def csp_report():
    """Receive CSP violation reports from browsers.
    Browsers send the violation details in a JSON payload.
    We log the violation and return 204 No Content.
    """
    data = request.get_json(silent=True) or {}
    # Log the CSP violation for tuning the policy
    # In production, send to external service or database
    current_app.logger.warning('CSP violation: %s', data)
    return '', 204


@security_bp.route('/csp-report/<path:unused>', methods=['GET'])
def csp_report_get(unused):
    """GET endpoint for report-uri directive compatibility."""
    return '', 204
