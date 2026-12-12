from functools import wraps

from flask import Blueprint, g, jsonify, request, current_app
import requests
import json
from google import genai
import re
from datetime import datetime, timedelta, timezone
from sqlalchemy.exc import IntegrityError
from backend.extensions import db
from backend.models import User, Repository, IssueAnalysis, Settings, ActivityLog, ChatMessage, SecurityCase, AuthEvent
from backend.services.vector_service import vector_service
from backend.services.issue_analysis import build_analysis_prompt, parse_analysis
from backend.services.pr_service import pr_service
from backend.realtime import emit_to_user
from backend.services.auth_service import get_current_user, require_csrf
from backend.services.github_client import fetch_pages, github_request
from backend.services.rate_limit import ai_limiter

api_bp = Blueprint('api', __name__)
api_bp.before_request(require_csrf)


def ai_rate_limited(view):
    """Reject an AI call when the user has used up their hourly quota."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not ai_limiter.allow(g.user.id):
            return jsonify({'error': 'AI rate limit reached. Try again later.'}), 429
        return view(*args, **kwargs)
    return wrapper


@api_bp.before_request
def require_login():
    if request.method == 'OPTIONS':
        return None
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    g.user = user


@api_bp.route('/repos')
def get_repos():
    user = g.user

    if user.access_token.startswith('local_'):
        return jsonify([])

    headers = {"Authorization": f"token {user.access_token}"}
    repos, error_response = fetch_pages(
        'https://api.github.com/user/repos',
        headers,
        params={'sort': 'updated', 'per_page': 100},
    )
    if error_response is not None:
        return jsonify({'error': 'Failed to fetch repositories from GitHub'}), error_response.status_code
    return jsonify(repos)

@api_bp.route('/security/alerts')
def get_security_alerts():
    user = g.user

    source = request.args.get('source', 'dependabot')
    source_paths = {
        'dependabot': 'dependabot/alerts',
        'code_scanning': 'code-scanning/alerts',
        'secret_scanning': 'secret-scanning/alerts'
    }
    if not isinstance(source, str) or source not in source_paths:
        return jsonify({'error': 'Unsupported security alert source.'}), 400

    if user.access_token.startswith('local_'):
        return jsonify({'alerts': [], 'repositories': [], 'repositories_total': 0, 'repositories_checked': 0, 'notice': 'Connect GitHub to review repository security alerts.'})

    monitored_repos = Repository.query.filter_by(user_id=user.id, is_monitored=True).all()
    headers = {
        'Authorization': f'token {user.access_token}',
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28'
    }
    alerts = []
    repositories = []

    for repo in monitored_repos[:20]:
        full_name = repo.full_name or ''
        if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', full_name):
            repositories.append({'name': full_name, 'status': 'error', 'message': 'Repository name is invalid.'})
            continue

        repo_alerts = []
        truncated = False
        status = None
        first_response = None
        network_error = False
        try:
            for page in range(1, 6):
                response = github_request(
                    'GET',
                    f'https://api.github.com/repos/{full_name}/{source_paths[source]}',
                    headers=headers,
                    params={'state': 'open', 'per_page': 100, 'page': page},
                )
                if page == 1:
                    first_response = response
                    status = response.status_code
                    if status != 200:
                        break
                if response.status_code != 200:
                    break
                batch = response.json()
                if not isinstance(batch, list):
                    break
                repo_alerts.extend(batch)
                if 'rel="next"' not in response.headers.get('Link', ''):
                    break
                if page == 5:
                    truncated = True
                    break
        except requests.RequestException:
            network_error = True

        if network_error:
            current_app.logger.exception('Security alert fetch failed for %s', full_name)
            repositories.append({'name': full_name, 'status': 'error', 'message': 'GitHub could not be reached.'})
            continue

        if status == 200:
            if not isinstance(repo_alerts, list):
                repositories.append({'name': full_name, 'status': 'error', 'message': 'GitHub returned an unexpected alert response.'})
                continue
            if any(not isinstance(alert, dict) for alert in repo_alerts):
                repositories.append({'name': full_name, 'status': 'error', 'message': 'GitHub returned a malformed alert.'})
                continue
            repositories.append({
                'name': full_name,
                'status': 'ok',
                'count': len(repo_alerts),
                'truncated': truncated
            })
            for alert in repo_alerts:
                if source == 'dependabot':
                    dependency = alert.get('dependency') or {}
                    package = dependency.get('package') or {}
                    vulnerability = alert.get('security_vulnerability') or {}
                    advisory = alert.get('security_advisory') or {}
                    first_patched = vulnerability.get('first_patched_version') or {}
                    normalized = {
                        'severity': vulnerability.get('severity') or 'unknown',
                        'summary': advisory.get('summary') or advisory.get('description') or 'No advisory summary provided.',
                        'ghsa_id': advisory.get('ghsa_id'),
                        'cve_id': advisory.get('cve_id'),
                        'package': package.get('name') or 'Unknown package',
                        'ecosystem': package.get('ecosystem') or 'Unknown ecosystem',
                        'vulnerable_range': vulnerability.get('vulnerable_version_range'),
                        'first_patched_version': first_patched.get('identifier'),
                        'manifest_path': dependency.get('manifest_path')
                    }
                elif source == 'code_scanning':
                    rule = alert.get('rule') or {}
                    instance = alert.get('most_recent_instance') or {}
                    location = instance.get('location') or {}
                    message = instance.get('message') or {}
                    normalized = {
                        'severity': rule.get('security_severity_level') or 'unknown',
                        'summary': rule.get('description') or rule.get('name') or 'Code scanning finding',
                        'package': rule.get('name') or rule.get('id') or 'Code scanning finding',
                        'ecosystem': (alert.get('tool') or {}).get('name') or 'Code scanning',
                        'detail': message.get('text'),
                        'manifest_path': location.get('path'),
                        'line': location.get('start_line')
                    }
                else:
                    secret_type = alert.get('secret_type_display_name') or alert.get('secret_type') or 'Secret detected'
                    publicly_leaked = bool(alert.get('publicly_leaked'))
                    normalized = {
                        'severity': 'unknown',
                        'summary': f"{secret_type} detected. Rotate or revoke the credential and review its exposure.",
                        'package': secret_type,
                        'ecosystem': 'Secret scanning',
                        'detail': 'GitHub reports this credential was publicly leaked.' if publicly_leaked else None,
                        'validity': alert.get('validity'),
                        'publicly_leaked': publicly_leaked
                    }

                alerts.append({
                    'id': f"{source}:{full_name}#{alert.get('number')}",
                    'number': alert.get('number'),
                    'source': source,
                    'repository': full_name,
                    'state': alert.get('state'),
                    'html_url': alert.get('html_url'),
                    'created_at': alert.get('created_at'),
                    'updated_at': alert.get('updated_at'),
                    **normalized
                })
        elif status == 403:
            repositories.append({
                'name': full_name,
                'status': 'permission_required',
                'message': 'GitHub denied access. The OAuth app may need the security_events scope, and your account needs access to repository security alerts.'
            })
        elif status == 404:
            repositories.append({
                'name': full_name,
                'status': 'unavailable',
                'message': 'Alerts are unavailable or not enabled for this repository.'
            })
        else:
            repositories.append({
                'name': full_name,
                'status': 'error',
                'message': f'GitHub returned status {response.status_code}.'
            })

    severity_order = {'critical': 0, 'high': 1, 'moderate': 2, 'medium': 2, 'low': 3, 'unknown': 4}
    alerts.sort(key=lambda item: (severity_order.get(item['severity'].lower(), 4), item['repository'], item['package'].lower()))
    return jsonify({
        'alerts': alerts,
        'repositories': repositories,
        'repositories_total': len(monitored_repos),
        'repositories_checked': min(len(monitored_repos), 20)
    })

def serialize_security_case(case):
    return {
        'id': case.id,
        'finding_id': case.finding_id,
        'source': case.source,
        'repository': case.repository,
        'alert_number': case.alert_number,
        'title': case.title,
        'severity': case.severity,
        'status': case.status,
        'evidence_url': case.evidence_url,
        'linked_work_item_number': case.linked_work_item_number,
        'linked_work_item_title': case.linked_work_item_title,
        'linked_work_item_url': case.linked_work_item_url,
        'linked_work_item_kind': case.linked_work_item_kind,
        'created_at': case.created_at.isoformat() + 'Z' if case.created_at else None,
        'updated_at': case.updated_at.isoformat() + 'Z' if case.updated_at else None
    }

@api_bp.route('/security/cases', methods=['GET', 'POST'])
def security_cases():
    user = g.user

    if request.method == 'GET':
        cases = SecurityCase.query.filter_by(user_id=user.id).order_by(SecurityCase.updated_at.desc()).limit(100).all()
        return jsonify([serialize_security_case(case) for case in cases])

    data = request.get_json(silent=True) or {}
    source = data.get('source')
    full_name = str(data.get('repository') or '').strip()
    try:
        alert_number = int(data.get('alert_number'))
    except (TypeError, ValueError):
        return jsonify({'error': 'A valid alert number is required.'}), 400

    source_paths = {
        'dependabot': 'dependabot/alerts',
        'code_scanning': 'code-scanning/alerts',
        'secret_scanning': 'secret-scanning/alerts'
    }
    if not isinstance(source, str) or source not in source_paths or alert_number < 1:
        return jsonify({'error': 'A supported security source and positive alert number are required.'}), 400
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', full_name):
        return jsonify({'error': 'Repository name is invalid.'}), 400

    monitored_repo = Repository.query.filter_by(user_id=user.id, full_name=full_name, is_monitored=True).first()
    if not monitored_repo:
        return jsonify({'error': 'This repository is not in your monitored repository list.'}), 403
    if user.access_token.startswith('local_'):
        return jsonify({'error': 'Connect GitHub before creating a security case.'}), 403

    finding_id = f'{source}:{full_name}#{alert_number}'
    existing = SecurityCase.query.filter_by(user_id=user.id, finding_id=finding_id).first()
    if existing:
        return jsonify({'case': serialize_security_case(existing), 'existing': True}), 200

    try:
        upstream = github_request(
            'GET',
            f'https://api.github.com/repos/{full_name}/{source_paths[source]}/{alert_number}',
            headers={
                'Authorization': f'token {user.access_token}',
                'Accept': 'application/vnd.github+json',
                'X-GitHub-Api-Version': '2022-11-28'
            },
        )
    except requests.RequestException:
        current_app.logger.exception('Could not validate security case finding %s', finding_id)
        return jsonify({'error': 'GitHub could not be reached to verify this finding.'}), 502

    if upstream.status_code != 200:
        return jsonify({'error': 'GitHub could not verify this alert. Check access and try refreshing.'}), upstream.status_code if upstream.status_code in (403, 404, 410, 422) else 502

    alert = upstream.json()
    if not isinstance(alert, dict):
        return jsonify({'error': 'GitHub returned an unexpected alert response.'}), 502
    if alert.get('state') != 'open':
        return jsonify({'error': 'Only currently open GitHub alerts can become new cases.'}), 409

    if source == 'dependabot':
        advisory = alert.get('security_advisory') or {}
        vulnerability = alert.get('security_vulnerability') or {}
        package = (alert.get('dependency') or {}).get('package') or {}
        title = f"{package.get('name') or 'Dependency'}: {advisory.get('summary') or 'Security advisory'}"
        severity = vulnerability.get('severity') or 'unknown'
    elif source == 'code_scanning':
        rule = alert.get('rule') or {}
        title = rule.get('description') or rule.get('name') or 'Code scanning finding'
        severity = rule.get('security_severity_level') or 'unknown'
    else:
        secret_type = alert.get('secret_type_display_name') or alert.get('secret_type') or 'Secret exposure'
        title = f'Secret exposure: {secret_type}'
        severity = 'unknown'

    case = SecurityCase(
        finding_id=finding_id,
        source=source,
        repository=full_name,
        alert_number=alert_number,
        title=title[:500],
        severity=severity[:30],
        status='new',
        evidence_url=alert.get('html_url'),
        user_id=user.id
    )
    db.session.add(case)
    try:
        db.session.add(ActivityLog(
            user_id=user.id,
            action_type='security_case_created',
            repo_name=full_name,
            issue_number=str(alert_number),
            details=f'Created a security case from {source} alert #{alert_number}'
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Could not save security case %s', finding_id)
        existing = SecurityCase.query.filter_by(user_id=user.id, finding_id=finding_id).first()
        if existing:
            return jsonify({'case': serialize_security_case(existing), 'existing': True}), 200
        return jsonify({'error': 'Could not save the security case.'}), 500

    return jsonify({'case': serialize_security_case(case), 'existing': False}), 201

@api_bp.route('/security/cases/<int:case_id>', methods=['PATCH'])
def update_security_case(case_id):
    user = g.user

    case = SecurityCase.query.filter_by(id=case_id, user_id=user.id).first()
    if not case:
        return jsonify({'error': 'Security case not found.'}), 404

    data = request.get_json(silent=True) or {}
    status = data.get('status')
    if not isinstance(status, str) or status not in {'new', 'investigating', 'accepted', 'resolved'}:
        return jsonify({'error': 'Status must be new, investigating, accepted, or resolved.'}), 400
    previous = case.status
    case.status = status
    db.session.add(ActivityLog(
        user_id=user.id,
        action_type='security_case_updated',
        repo_name=case.repository,
        issue_number=str(case.alert_number),
        details=f'Security case #{case.id} changed from {previous} to {status}'
    ))
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Could not update security case %s', case.id)
        return jsonify({'error': 'Could not update the security case.'}), 500
    return jsonify({'case': serialize_security_case(case)})

@api_bp.route('/security/cases/<int:case_id>/related-work', methods=['GET', 'PUT', 'DELETE'])
def related_security_work(case_id):
    user = g.user
    case = SecurityCase.query.filter_by(id=case_id, user_id=user.id).first()
    if not case:
        return jsonify({'error': 'Security case not found.'}), 404
    if not Repository.query.filter_by(user_id=user.id, full_name=case.repository, is_monitored=True).first():
        return jsonify({'error': 'This repository is no longer monitored for this account.'}), 403
    if request.method == 'DELETE':
        case.linked_work_item_number = None
        case.linked_work_item_title = None
        case.linked_work_item_url = None
        case.linked_work_item_kind = None
        db.session.add(ActivityLog(user_id=user.id, action_type='security_case_link_removed', repo_name=case.repository,
                                   issue_number=str(case.alert_number), details=f'Removed linked GitHub work item from security case #{case.id}'))
        db.session.commit()
        return jsonify({'case': serialize_security_case(case)})

    if request.method == 'PUT':
        data = request.get_json(silent=True) or {}
        try:
            number = int(data.get('number'))
        except (TypeError, ValueError):
            return jsonify({'error': 'A valid GitHub issue or pull request number is required.'}), 400
        if number < 1 or user.access_token.startswith('local_'):
            return jsonify({'error': 'Connect GitHub and provide a positive work item number.'}), 400
        try:
            response = github_request(
                'GET',
                f'https://api.github.com/repos/{case.repository}/issues/{number}',
                headers={'Authorization': f'token {user.access_token}', 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'},
            )
        except requests.RequestException:
            current_app.logger.exception('Could not verify linked work item for case %s', case.id)
            return jsonify({'error': 'GitHub could not be reached to verify this work item.'}), 502
        if response.status_code != 200:
            return jsonify({'error': 'GitHub could not verify this work item in the case repository.'}), 502 if response.status_code >= 500 else 404
        item = response.json()
        if not isinstance(item, dict) or item.get('state') != 'open' or not isinstance(item.get('title'), str) or not isinstance(item.get('html_url'), str):
            return jsonify({'error': 'Only an open GitHub issue or pull request can be linked.'}), 409
        kind = 'pull_request' if isinstance(item.get('pull_request'), dict) else 'issue'
        case.linked_work_item_number = number
        case.linked_work_item_title = item['title'][:500]
        case.linked_work_item_url = item['html_url'][:500]
        case.linked_work_item_kind = kind
        db.session.add(ActivityLog(user_id=user.id, action_type='security_case_linked', repo_name=case.repository,
                                   issue_number=str(case.alert_number), details=f'Linked GitHub {kind.replace("_", " ")} #{number} to security case #{case.id}'))
        db.session.commit()
        return jsonify({'case': serialize_security_case(case)})

    if user.access_token.startswith('local_'):
        return jsonify({'error': 'Connect GitHub to find related work items.'}), 403
    try:
        response = github_request(
            'GET',
            f'https://api.github.com/repos/{case.repository}/issues',
            headers={'Authorization': f'token {user.access_token}', 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'},
            params={'state': 'open', 'per_page': 100, 'sort': 'updated', 'direction': 'desc'},
        )
    except requests.RequestException:
        current_app.logger.exception('Could not find related work for case %s', case.id)
        return jsonify({'error': 'GitHub could not be reached to find related work.'}), 502
    if response.status_code != 200:
        return jsonify({'error': 'GitHub could not load open issues and pull requests for this repository.'}), 502 if response.status_code >= 500 else response.status_code
    items = response.json()
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        return jsonify({'error': 'GitHub returned an unexpected work item response.'}), 502

    text = case.title.lower()
    tokens = {token for token in re.findall(r'[a-z0-9][a-z0-9_.+-]{2,}', text) if token not in {'security', 'alert', 'issue', 'case', 'dependency', 'vulnerability', 'advisory', 'detected'}}
    candidates = []
    for item in items:
        title = item.get('title') if isinstance(item.get('title'), str) else ''
        body = item.get('body') if isinstance(item.get('body'), str) else ''
        haystack = f'{title} {body}'.lower()
        shared = sorted(token for token in tokens if token in haystack)
        if not shared:
            continue
        score = min(95, 35 + 20 * len(shared))
        candidates.append({'number': item.get('number'), 'title': title, 'html_url': item.get('html_url'),
                           'kind': 'pull_request' if isinstance(item.get('pull_request'), dict) else 'issue',
                           'updated_at': item.get('updated_at'), 'match_score': score,
                           'evidence': shared[:5], 'review_required': True})
    candidates.sort(key=lambda candidate: (-candidate['match_score'], candidate['number'] or 0))
    return jsonify({'candidates': candidates[:8], 'scanned': len(items), 'truncated': 'rel="next"' in response.headers.get('Link', '')})

@api_bp.route('/repos/select', methods=['POST'])
def select_repos():
    user = g.user

    data = request.get_json(silent=True) or {}
    repo_ids = data.get('repo_ids', [])
    if not isinstance(repo_ids, list):
        return jsonify({'error': 'repo_ids must be a list'}), 400

    added = 0
    for repo_id in repo_ids:
        repo_id = str(repo_id)

        repo_exists = Repository.query.filter_by(github_repo_id=repo_id, user_id=user.id).first()
        if repo_exists:
            continue

        try:
            res = github_request(
                'GET',
                f"https://api.github.com/repositories/{repo_id}",
                headers={"Authorization": f"token {user.access_token}"},
            )
        except requests.RequestException:
            current_app.logger.exception('Could not fetch repository %s', repo_id)
            continue

        if not res.ok:
            continue

        repo_data = res.json()
        db.session.add(Repository(
            user_id=user.id,
            github_repo_id=repo_id,
            name=repo_data['name'],
            full_name=repo_data['full_name'],
            description=repo_data.get('description'),
            is_monitored=True
        ))
        try:
            db.session.commit()
            added += 1
        except IntegrityError:
            # Another request added this repository for the same user first.
            db.session.rollback()
        except Exception:
            db.session.rollback()
            current_app.logger.exception('Could not monitor repository %s', repo_id)

    try:
        db.session.add(ActivityLog(
            user_id=user.id,
            action_type='system',
            details=f"Started monitoring {added} repositories"
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Could not record repository selection')

    return jsonify({'status': 'success', 'added': added, 'message': f'Now monitoring {added} repositories'})

@api_bp.route('/issues')
def get_issues():
    user = g.user
        
    state = request.args.get('state', 'all')
    sort = request.args.get('sort', 'updated')
    direction = request.args.get('direction', 'desc')
    try:
        page = max(1, int(request.args.get('page', 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = min(100, max(1, int(request.args.get('per_page', 30))))
    except (TypeError, ValueError):
        per_page = 30
    if user.access_token.startswith('local_'):
        return jsonify([])

    monitored_repos = Repository.query.filter_by(user_id=user.id, is_monitored=True).all()
    headers = {"Authorization": f"token {user.access_token}"}

    if monitored_repos:
        repo_query = "+".join([f"repo:{r.full_name}" for r in monitored_repos[:20]])
        response = github_request(
            'GET',
            'https://api.github.com/search/issues',
            headers=headers,
            params={'q': f'{repo_query}+is:issue+state:{state}', 'sort': sort, 'order': direction, 'page': page, 'per_page': per_page},
        )
    else:
        response = github_request(
            'GET',
            'https://api.github.com/issues',
            headers=headers,
            params={'filter': 'all', 'state': state, 'sort': sort, 'direction': direction, 'page': page, 'per_page': per_page},
        )

    if response.status_code != 200:
        return jsonify({'error': 'Failed to fetch issues from GitHub'}), response.status_code

    data = response.json()
    issues = data.get('items', data) if isinstance(data, dict) else data
    return jsonify(issues)

@api_bp.route('/issues/<owner>/<repo>/<int:number>')
def get_issue_detail(owner, repo, number):
    user = g.user
        
    response = github_request(
        'GET',
        f"https://api.github.com/repos/{owner}/{repo}/issues/{number}",
        headers={"Authorization": f"token {user.access_token}"},
    )

    if response.status_code != 200:
        return jsonify({'error': 'Failed to fetch issue details'}), response.status_code
        
    return jsonify(response.json())

@api_bp.route('/analyze-issue', methods=['POST'])
@ai_rate_limited
def analyze_issue():
    user = g.user
        
    data = request.json or {}
    issue_number = data.get('number')
    repo_full_name = data.get('repo_full_name')
    title = data.get('title')
    body = data.get('body')
    
    if not issue_number or not repo_full_name:
        return jsonify({'error': 'Missing issue number or repo name'}), 400
        
    analysis = IssueAnalysis.query.filter_by(
        user_id=user.id,
        issue_number=issue_number,
        repo_full_name=repo_full_name
    ).first()
    
    if analysis:
        try:
            stored_summary = json.loads(analysis.summary or '{}')
            if not isinstance(stored_summary, dict):
                stored_summary = {'summary': analysis.summary}
        except (json.JSONDecodeError, TypeError):
            stored_summary = {'summary': analysis.summary}
        return jsonify({
            'summary': stored_summary.get('summary'),
            'rationale': stored_summary.get('rationale') or analysis.suggested_action or 'Suggested from the issue context.',
            'label': analysis.label,
            'priority': analysis.priority,
            'suggested_action': analysis.suggested_action,
            'confidence': analysis.ai_score or 60,
            'cached': True
        })
        
    try:
        client = genai.Client(api_key=current_app.config['GEMINI_API_KEY'])

        response = client.models.generate_content(
            model=current_app.config["GEMINI_MODEL"],
            contents=build_analysis_prompt(title, body)
        )

        try:
            result = parse_analysis(response.text)
        except json.JSONDecodeError:
            return jsonify({'error': 'AI returned malformed JSON'}), 500
        
        try:
            confidence = max(0, min(100, int(result.get('confidence', 60))))
        except (TypeError, ValueError):
            confidence = 60
        result['confidence'] = confidence

        new_analysis = IssueAnalysis(
            user_id=user.id,
            issue_number=issue_number,
            repo_full_name=repo_full_name,
            summary=json.dumps({
                'summary': result.get('summary'),
                'rationale': result.get('rationale')
            }),
            label=result.get('label'),
            priority=result.get('priority'),
            suggested_action=result.get('suggested_action'),
            ai_score=confidence
        )
        db.session.add(new_analysis)
        db.session.commit()
        
        try:
            vector_service.index_issue(
                issue_id=f"{repo_full_name}#{issue_number}",
                title=title,
                body=body,
                metadata={
                    'repo': repo_full_name,
                    'number': issue_number,
                    'title': title
                }
            )
        except Exception as ve:
            print(f"Vector indexing error: {ve}")
            
        return jsonify(result)
        
    except Exception as e:
        print(f"Gemini API error: {e}")
        return jsonify({'error': 'Failed to analyze issue with AI'}), 500

@api_bp.route('/triage/<owner>/<repo>/<int:number>/apply-label', methods=['POST'])
def apply_triage_label(owner, repo, number):
    user = g.user

    data = request.json or {}
    label = str(data.get('label', '')).strip()
    if not label or len(label) > 50:
        return jsonify({'error': 'A label between 1 and 50 characters is required'}), 400

    response = github_request(
        'POST',
        f"https://api.github.com/repos/{owner}/{repo}/issues/{number}/labels",
        headers={"Authorization": f"token {user.access_token}"},
        json={"labels": [label]}
    )
    if not response.ok:
        return jsonify({'error': 'GitHub rejected the label', 'details': response.text}), response.status_code

    try:
        db.session.add(ActivityLog(
            user_id=user.id,
            action_type='triage_label',
            issue_number=str(number),
            repo_name=f'{owner}/{repo}',
            details=f"Reviewed AI triage suggestion and applied label '{label}' to #{number}"
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Could not record triage action')

    return jsonify({'status': 'success', 'labels': response.json()})

@api_bp.route('/issues/<owner>/<repo>/<int:number>/label', methods=['POST'])
def add_label(owner, repo, number):
    user = g.user
        
    labels = request.json.get('labels', [])
    response = github_request(
        'POST',
        f"https://api.github.com/repos/{owner}/{repo}/issues/{number}/labels",
        headers={"Authorization": f"token {user.access_token}"},
        json={"labels": labels}
    )
    
    return jsonify(response.json()), response.status_code

@api_bp.route('/issues/<owner>/<repo>/<int:number>/assign', methods=['POST'])
def assign_user(owner, repo, number):
    user = g.user
        
    assignees = request.json.get('assignees', [])
    response = github_request(
        'POST',
        f"https://api.github.com/repos/{owner}/{repo}/issues/{number}/assignees",
        headers={"Authorization": f"token {user.access_token}"},
        json={"assignees": assignees}
    )
    
    return jsonify(response.json()), response.status_code

@api_bp.route('/issues/<owner>/<repo>/<int:number>/comment', methods=['POST'])
def add_comment(owner, repo, number):
    user = g.user
        
    body = request.json.get('body')
    response = github_request(
        'POST',
        f"https://api.github.com/repos/{owner}/{repo}/issues/{number}/comments",
        headers={"Authorization": f"token {user.access_token}"},
        json={"body": body}
    )
    
    return jsonify(response.json()), response.status_code

@api_bp.route('/issues/<owner>/<repo>/<int:number>/close', methods=['POST'])
def close_issue(owner, repo, number):
    user = g.user
        
    response = github_request(
        'PATCH',
        f"https://api.github.com/repos/{owner}/{repo}/issues/{number}",
        headers={"Authorization": f"token {user.access_token}"},
        json={"state": "closed"}
    )
    
    return jsonify(response.json()), response.status_code
@api_bp.route('/issues/duplicates', methods=['POST'])
@ai_rate_limited
def find_duplicates():
    user = g.user
        
    data = request.json or {}
    title = data.get('title')
    body = data.get('body')
    repo_full_name = data.get('repo_full_name')
    current_issue_id = f"{repo_full_name}#{data.get('number')}"
    
    if not title:
        return jsonify({'error': 'Title is required'}), 400
        
    try:

        results = vector_service.find_similar_issues(
            title=title,
            body=body,
            n_results=6,
            metadata_filter={'repo': repo_full_name} if repo_full_name else None
        )
        
        filtered_results = [r for r in results if r['id'] != current_issue_id][:5]
        
        return jsonify(filtered_results)
    except Exception as e:
        print(f"Duplicate search error: {e}")
        return jsonify({'error': str(e)}), 500

@api_bp.route('/settings')
def get_settings():
    user = g.user
        
    settings = Settings.query.filter_by(user_id=user.id).first()
    if not settings:
        settings = Settings(user_id=user.id)
        db.session.add(settings)
        db.session.commit()
        
    return jsonify({
        'auto_mode': settings.auto_mode,
        'agent_personality': settings.agent_personality,
        'rules': json.loads(settings.rules_json or '[]'),
        'notifications': json.loads(settings.notification_prefs or '{}')
    })

@api_bp.route('/settings/update', methods=['POST'])
def update_settings():
    user = g.user
        
    data = request.json
    settings = Settings.query.filter_by(user_id=user.id).first()
    if not settings:
        settings = Settings(user_id=user.id)
        db.session.add(settings)
        
    if 'auto_mode' in data:
        settings.auto_mode = data['auto_mode']
    if 'agent_personality' in data:
        settings.agent_personality = data['agent_personality']
    if 'rules' in data:
        settings.rules_json = json.dumps(data['rules'])
    if 'notifications' in data:
        settings.notification_prefs = json.dumps(data['notifications'])
        
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to save settings', 'details': str(e)}), 500
    
    emit_to_user(user.id, 'settings_updated', {
        'auto_mode': settings.auto_mode,
        'agent_personality': settings.agent_personality
    })
    
    return jsonify({
        'status': 'success', 
        'auto_mode': settings.auto_mode,
        'agent_personality': settings.agent_personality
    })

@api_bp.route('/chat/history')
def get_chat_history():
    user = g.user
        
    messages = ChatMessage.query.filter_by(user_id=user.id).order_by(ChatMessage.timestamp.asc()).all()
    return jsonify([{
        'role': m.role,
        'content': m.content,
        'timestamp': m.timestamp.isoformat()
    } for m in messages])

@api_bp.route('/chat/sessions')
def get_chat_sessions():
    user = g.user
    
    from sqlalchemy import func
    results = db.session.query(
        func.date(ChatMessage.timestamp),
        func.max(ChatMessage.content)
    ).filter(ChatMessage.user_id == user.id, ChatMessage.role == 'user')\
     .group_by(func.date(ChatMessage.timestamp))\
     .order_by(func.date(ChatMessage.timestamp).desc()).all()
    
    return jsonify([{
        'id': str(date),
        'title': content[:30] + '...',
        'date': str(date)
    } for date, content in results])

@api_bp.route('/chat-command', methods=['POST'])
@ai_rate_limited
def chat_command():
    user = g.user
        
    command = request.json.get('command')
    if not command:
        return jsonify({'error': 'No command provided'}), 400
        
    user_msg = ChatMessage(user_id=user.id, role='user', content=command)
    db.session.add(user_msg)
    db.session.commit()
        
    issues = []
    if not user.access_token.startswith('local_'):
        github_url = "https://api.github.com/issues?filter=all&state=open&per_page=50"
        issues_resp = github_request(
            'GET',
            github_url,
            headers={"Authorization": f"token {user.access_token}"}
        )
        if issues_resp.status_code == 200:
            issues = issues_resp.json()
    
    try:
        client = genai.Client(api_key=current_app.config['GEMINI_API_KEY'])
        
        issues_list = issues if isinstance(issues, list) else []

        issues_summary = [
            {
                "number": i['number'], 
                "title": i['title'][:80] + ('...' if len(i['title']) > 80 else ''), 
                "labels": [l['name'] for l in i['labels']][:3],
                "repo": i.get('repository', {}).get('full_name')
            } 
            for i in issues_list if isinstance(i, dict) and 'pull_request' not in i
        ][:30]
        
        settings = Settings.query.filter_by(user_id=user.id).first()
        personality = settings.agent_personality if settings else 'generalist'
        
        personality_prompts = {
            'generalist': "You are a highly capable AI GitHub Assistant focused on balanced triage and efficiency.",
            'security': "You are a strict Security Sentry. Prioritize vulnerabilities, strict access control, and labeling potential risks.",
            'community': "You are a friendly Community Liaison. Focus on welcoming contributors, being helpful, and encouraging collaboration."
        }
        
        prompt = f"""{personality_prompts.get(personality, personality_prompts['generalist'])}
        The user is interacting with you about their GitHub issues.
        User Message: "{command}"
        
        Current Issues Context: {json.dumps(issues_summary)}
        
        Your Goal:
        1. Provide a helpful, natural language response to the user's query or command.
        2. If the user asks you to take an action (like labeling, closing, or commenting), identify those actions.
        3. Even if you are just answering a question (like "Which issues are high priority?"), explain your reasoning clearly.
        
        Respond ONLY with a valid JSON object in this exact format:
        {{
            "response": "A conversational, helpful reply to the user (use markdown for bolding/lists if needed)",
            "actions": [
                {{"type": "label", "issue": 123, "label": "bug", "repo": "owner/repo"}},
                {{"type": "comment", "issue": 123, "content": "message", "repo": "owner/repo"}},
                {{"type": "close", "issue": 123, "repo": "owner/repo"}}
            ],
            "prediction": {{
                "estimated_days": 2.5,
                "confidence": 0.9,
                "reasoning": "Explain why this resolution time is predicted (complexity, priority, historical data)"
            }}
        }}
        
        If no actions are needed, return an empty list for "actions".
        """
        
        response = client.models.generate_content(model=current_app.config["GEMINI_MODEL"], contents=prompt)
        content = response.text

        if content.startswith('```json'):
            content = content.replace('```json', '').replace('```', '').strip()
        elif content.startswith('```'):
            content = content.replace('```', '').strip()
            
        ai_data = json.loads(content)
        actions = ai_data.get('actions', [])
        response_text = ai_data.get('response', 'Command processed successfully.')
        prediction = ai_data.get('prediction')
        
        ai_msg = ChatMessage(user_id=user.id, role='assistant', content=response_text)
        db.session.add(ai_msg)
        db.session.commit()
        
        results = []
        headers = {"Authorization": f"token {user.access_token}"}
        
        for action_req in actions:
            action_type = action_req.get('type')
            issue_num = action_req.get('issue')
            repo_name = action_req.get('repo')
            
            if not repo_name or not issue_num:
                continue
                
            owner, repo = repo_name.split('/')
            success = False
            error_msg = ""
            
            try:
                if action_type == 'label':
                    label = action_req.get('label')
                    gh_url = f"https://api.github.com/repos/{owner}/{repo}/issues/{issue_num}/labels"
                    resp = github_request('POST', gh_url, headers=headers, json={"labels": [label] if isinstance(label, str) else label})
                    success = resp.status_code in [200, 201]
                
                elif action_type == 'comment':
                    body = action_req.get('content')
                    gh_url = f"https://api.github.com/repos/{owner}/{repo}/issues/{issue_num}/comments"
                    resp = github_request('POST', gh_url, headers=headers, json={"body": body})
                    success = resp.status_code == 201
                
                elif action_type == 'close':
                    gh_url = f"https://api.github.com/repos/{owner}/{repo}/issues/{issue_num}"
                    resp = github_request('PATCH', gh_url, headers=headers, json={"state": "closed"})
                    success = resp.status_code == 200
                
                if success:
                    log = ActivityLog(
                        user_id=user.id,
                        action_type=action_type,
                        issue_number=issue_num,
                        repo_name=repo_name,
                        details=f"AI Agent: Successfully performed {action_type} on #{issue_num}"
                    )
                    db.session.add(log)
                    results.append({'action': action_type, 'issue': issue_num, 'status': 'success'})
                    
                    emit_to_user(user.id, 'activity_update', {
                        'action': action_type,
                        'issue': issue_num,
                        'repo': repo_name,
                        'status': 'success'
                    })
                else:
                    print(f"GitHub API Error for {action_type}: {resp.text}")
                    results.append({'action': action_type, 'issue': issue_num, 'status': 'failed', 'error': resp.text})
                    
            except Exception as e:
                print(f"Action execution error: {e}")
                results.append({'action': action_type, 'issue': issue_num, 'status': 'error', 'error': str(e)})
            
        db.session.commit()
        
        return jsonify({
            'response': response_text,
            'executed': results,
            'prediction': prediction
        })
        
    except Exception as e:
        print(f"Chat command error: {e}")
        return jsonify({'error': str(e)}), 500

@api_bp.route('/activity')
def get_activity():
    user = g.user
        
    local_logs = ActivityLog.query.filter_by(user_id=user.id).order_by(ActivityLog.timestamp.desc()).all()
    formatted_local = [{
        'id': f"local_{l.id}",
        'action_type': l.action_type,
        'issue_number': l.issue_number,
        'repo_name': l.repo_name,
        'details': l.details,
        'timestamp': l.timestamp.isoformat(),
        'source': 'ai_agent'
    } for l in local_logs]

    github_events = []
    if not user.access_token.startswith('local_'):
        try:
            events, _ = fetch_pages(
                f"https://api.github.com/users/{user.username}/events/public",
                {"Authorization": f"token {user.access_token}"},
                params={'per_page': 30},
                max_pages=3,
            )
            if events:
                for ev in events:
                    github_events.append({
                        'id': ev['id'],
                        'action_type': ev['type'].replace('Event', '').lower(),
                        'repo_name': ev['repo']['name'],
                        'details': f"Performed {ev['type']} on GitHub",
                        'timestamp': ev['created_at'],
                        'source': 'github'
                    })
        except Exception as e:
            print(f"Failed to fetch GH events: {e}")

    all_activity = formatted_local + github_events
    all_activity.sort(key=lambda x: x['timestamp'], reverse=True)
    
    return jsonify(all_activity)

@api_bp.route('/activity/<int:log_id>/undo', methods=['POST'])
def undo_action(log_id):
    user = g.user
        
    log = ActivityLog.query.filter_by(id=log_id, user_id=user.id).first()
    if not log:
        return jsonify({'error': 'Log entry not found'}), 404
        
    if log.action_type != 'close':
        return jsonify({
            'error': f"Cannot undo a '{log.action_type}' action automatically. "
                     'Change it on GitHub instead.'
        }), 400

    if user.access_token.startswith('local_') or '/' not in (log.repo_name or ''):
        return jsonify({
            'error': 'This entry cannot be undone without a GitHub login. '
                     'The log entry is kept.'
        }), 400

    owner, repo = log.repo_name.split('/', 1)
    github_url = f"https://api.github.com/repos/{owner}/{repo}/issues/{log.issue_number}"
    try:
        response = github_request(
            'PATCH',
            github_url,
            headers={"Authorization": f"token {user.access_token}"},
            json={"state": "open"}
        )
    except Exception as error:
        current_app.logger.exception('Undo failed for activity log %s', log_id)
        return jsonify({
            'error': 'GitHub did not confirm the undo. The log entry is kept.',
            'details': str(error)
        }), 502

    if response.status_code != 200:
        current_app.logger.warning(
            'Undo rejected for activity log %s: %s %s',
            log_id, response.status_code, response.text
        )
        return jsonify({
            'error': 'GitHub did not confirm the undo. The log entry is kept.',
            'details': response.text
        }), 502

    db.session.delete(log)
    db.session.commit()
    return jsonify({'status': 'success', 'message': 'Action undone'})

@api_bp.route('/admin/auth-events')
def get_auth_events():
    """List recent sign-in events and rate-limit hits."""
    page = max(1, request.args.get('page', 1, type=int))
    per_page = request.args.get('per_page', 50, type=int)
    events = AuthEvent.query.order_by(AuthEvent.created_at.desc())
    total = events.count()
    events = events.limit(per_page).offset((page - 1) * per_page).all()
    return jsonify({
        'events': [{
            'event': e.event,
            'email': e.email,
            'ip_address': e.ip_address,
            'user_id': e.user_id,
            'created_at': e.created_at.isoformat() + 'Z'
        } for e in events],
        'total': total,
        'page': page,
        'per_page': per_page
    })


def get_heatmap_data():
    user = g.user
    
    year_param = request.args.get('year')
    heatmap = {}
    
    if year_param:
        try:
            year = int(year_param)
            start_date = datetime(year, 1, 1)
            end_date = datetime(year, 12, 31, 23, 59, 59)

            from_str = start_date.isoformat() + "Z"
            to_str = end_date.isoformat() + "Z"
        except ValueError:
            return jsonify({'error': 'Invalid year format'}), 400
    else:
        end_date = datetime.now(timezone.utc)
        start_date = end_date - timedelta(days=365)
        from_str = None
        to_str = None

    if not user.access_token.startswith('local_'):
        try:
            query = """
            query($userName:String!, $from:DateTime, $to:DateTime) {
              user(login: $userName) {
                contributionsCollection(from: $from, to: $to) {
                  contributionCalendar {
                    weeks {
                      contributionDays {
                        contributionCount
                        date
                      }
                    }
                  }
                }
              }
            }
            """
            variables = {"userName": user.username}
            if from_str and to_str:
                variables["from"] = from_str
                variables["to"] = to_str
                
            headers = {"Authorization": f"token {user.access_token}"}
            
            res = github_request(
                'POST',
                'https://api.github.com/graphql',
                json={'query': query, 'variables': variables},
                headers=headers
            )
            
            if res.ok:
                data = res.json()
                weeks = data.get('data', {}).get('user', {}).get('contributionsCollection', {}).get('contributionCalendar', {}).get('weeks', [])
                for week in weeks:
                    for day in week.get('contributionDays', []):
                        heatmap[day['date']] = day['contributionCount']
        except Exception as e:
            print(f"GitHub GraphQL error: {e}")

    from sqlalchemy import func
    results = db.session.query(
        func.date(ActivityLog.timestamp),
        func.count(ActivityLog.id)
    ).filter(
        ActivityLog.user_id == user.id,
        ActivityLog.timestamp >= start_date,
        ActivityLog.timestamp <= end_date
    ).group_by(func.date(ActivityLog.timestamp)).all()
    
    for date, count in results:
        date_str = str(date)
        heatmap[date_str] = heatmap.get(date_str, 0) + count
        
    return jsonify(heatmap)

@api_bp.route('/stats')
def get_stats():
    user = g.user
        
    high = 0
    med = 0
    low = 0
    labels_count = {}
    
    if user.access_token.startswith('local_'):
        issues = []
        repos_count = 0
    else:

        monitored_repos = Repository.query.filter_by(user_id=user.id, is_monitored=True).all()
        repos_count = len(monitored_repos) if monitored_repos else 0
        
        if repos_count > 0:

            repo_query = "+".join([f"repo:{r.full_name}" for r in monitored_repos[:15]])
            search_url = f"https://api.github.com/search/issues?q={repo_query}+is:issue+state:open&per_page=100"
            resp = github_request('GET', search_url, headers={"Authorization": f"token {user.access_token}"})
            issues = resp.json().get('items', []) if resp.status_code == 200 else []
        else:

            search_url = f"https://api.github.com/search/issues?q=author:{user.username}+is:issue+state:open&per_page=100"
            resp = github_request('GET', search_url, headers={"Authorization": f"token {user.access_token}"})
            issues = resp.json().get('items', []) if resp.status_code == 200 else []

        if repos_count == 0:
            repo_resp = github_request('GET', "https://api.github.com/user/repos?per_page=1", headers={"Authorization": f"token {user.access_token}"})
            if repo_resp.status_code == 200:
                link = repo_resp.headers.get('Link', '')
                if 'rel="last"' in link:
                    match = re.search(r'[?&]page=(\d+)[^>]*>; rel="last"', link)
                    repos_count = int(match.group(1)) if match else 1
                else:
                    repos_count = len(repo_resp.json())

    for i in issues:
        if not isinstance(i, dict): continue
        title = i.get('title', '').lower()

        if any(kw in title for kw in ['urgent', 'critical', 'crash', 'security', 'break']): high += 1
        elif any(kw in title for kw in ['bug', 'fix', 'error', 'issue']): med += 1
        else: low += 1
        
        for l in i.get('labels', []):
            name = l.get('name')
            if name: labels_count[name] = labels_count.get(name, 0) + 1

    actions_count = ActivityLog.query.filter_by(user_id=user.id).count()

    closed_today = 0
    if not user.access_token.startswith('local_'):
        try:
            today_str = (datetime.now(timezone.utc) - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
            closed_url = f"https://api.github.com/search/issues?q=author:{user.username}+is:issue+state:closed+closed:>{today_str}&per_page=20"
            closed_resp = github_request('GET', closed_url, headers={"Authorization": f"token {user.access_token}"})
            if closed_resp.status_code == 200:
                closed_today = closed_resp.json().get('total_count', 0)
        except Exception as e:
            print(f"closed_today fetch error: {e}")

    return jsonify({
        'open_issues': len(issues),
        'total_issues': len(issues),
        'repos_count': repos_count,
        'closed_today': closed_today,
        'high_priority': high,
        'actions_performed': actions_count,
        'model': current_app.config['GEMINI_MODEL'],
        'priority_dist': [
            {'name': 'High', 'count': high, 'color': 'var(--accent-pink)'},
            {'name': 'Medium', 'count': med, 'color': 'var(--accent-orange)'},
            {'name': 'Low', 'count': low, 'color': 'var(--accent-green)'},
        ],
        'labels_dist': sorted([{'name': k, 'count': v} for k, v in labels_count.items()], key=lambda x: x['count'], reverse=True)[:5]
    })

@api_bp.route('/orgs')
def get_orgs():
    user = g.user
    
    if user.access_token.startswith('local_'):
        return jsonify([])

    res = github_request(
        'GET',
        "https://api.github.com/user/orgs",
        headers={"Authorization": f"token {user.access_token}"}
    )
    return jsonify(res.json()), res.status_code

@api_bp.route('/sync/prs', methods=['POST'])
def sync_prs():
    user = g.user
    
    monitored_repos = Repository.query.filter_by(user_id=user.id, is_monitored=True).all()
    count = 0
    for repo in monitored_repos:
        try:
            pr_service.monitor_pull_requests(user, repo.full_name)
            count += 1
        except Exception as e:
            print(f"Background PR sync error for {repo.full_name}: {e}")
            
    return jsonify({'status': 'success', 'repos_synced': count})

@api_bp.route('/orgs/<org>/stats')
def get_org_stats(org):
    user = g.user
    
    if user.access_token.startswith('local_'):
        return jsonify({})

    headers = {"Authorization": f"token {user.access_token}"}
    
    repos, error_response = fetch_pages(
        f"https://api.github.com/orgs/{org}/repos",
        headers,
        params={'per_page': 100},
    )
    if error_response is not None:
        return jsonify({'error': 'Failed to fetch org repos'}), error_response.status_code
    repos = repos or []
    
    open_issues = 0
    repos_data = []
    
    for r in repos:
        r_open = r.get('open_issues_count', 0)
        open_issues += r_open
        repos_data.append({
            'name': r['name'],
            'full_name': r['full_name'],
            'open_issues': r_open,
            'stars': r.get('stargazers_count', 0),
            'last_updated': r.get('updated_at')
        })
        
    repos_data.sort(key=lambda x: x['open_issues'], reverse=True)
    
    avg_response = 1.2

    pr_velocity = round(len([r for r in repos if isinstance(r.get('pushed_at'), str) and datetime.fromisoformat(r['pushed_at'].replace('Z', '+00:00')) > datetime.now(timezone.utc) - timedelta(days=7)]) / 1.5, 1)
    
    total_stars = sum(r.get('stargazers_count', 0) for r in repos)
    issue_density = open_issues / (len(repos) or 1)
    health_score = max(5, min(100, 100 - (issue_density * 5) + (total_stars / 100)))

    ai_insight = "This organization looks healthy. Issue density is low."
    if health_score < 60:
        ai_insight = "High issue backlog detected. Priority triage is recommended."
    elif total_stars > 1000:
        ai_insight = "Popular organization with active community. Focus on PR velocity."

    return jsonify({
        'org': org,
        'total_repos': len(repos),
        'total_open_issues': open_issues,
        'top_repos': repos_data[:10],
        'health_score': round(health_score, 1),
        'benchmarks': {
            'avg_response_time': f"{avg_response} days",
            'pr_velocity': f"{pr_velocity} / week"
        },
        'ai_insight': ai_insight
    })
@api_bp.route('/repos/<path:repo_name>/prs')
def get_repo_prs(repo_name):
    user = g.user
        
    if user.access_token.startswith('local_'):
        return jsonify([])
        
    headers = {"Authorization": f"token {user.access_token}"}
    url = f"https://api.github.com/repos/{repo_name}/pulls?state=open"
    
    try:
        res = github_request('GET', url, headers=headers)
        return jsonify(res.json())
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@api_bp.route('/repos/<path:repo_name>/prs/<int:pr_number>/predict')
@ai_rate_limited
def predict_pr(repo_name, pr_number):
    user = g.user
        
    prediction = pr_service.predict_pr_impact(user, repo_name, pr_number)
    return jsonify(prediction)
