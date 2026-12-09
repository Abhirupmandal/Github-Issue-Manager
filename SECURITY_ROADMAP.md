# IssueAgent Security and Enterprise Roadmap

## Product direction

IssueAgent is evolving toward a security operations workspace for teams that build on GitHub. Its differentiator is connecting a finding to the issue, owner, pull request, remediation decision, and verification evidence in one auditable workflow.

## Implemented foundation

- Human-reviewed GitHub issue triage and activity history.
- Read-only Security Center for GitHub Dependabot, code-scanning, and secret-scanning alerts from monitored repositories.
- Source links, per-repository access status, pagination warnings, and secret-value redaction.
- Persistent security cases created only after the backend re-verifies an open upstream alert; per-user case status and activity entries.
- Hashed, expiring application sessions separate from GitHub provider credentials; GitHub OAuth state validation and callback tokens delivered in the URL fragment.

## 37 advanced product concepts

The status labels distinguish working functionality from concepts that still need implementation. This is a product backlog, not a claim that every capability already exists.

1. **Multi-source finding inbox — Implemented:** switch between Dependabot, Code Scanning, and Secret Scanning sources.
2. **Upstream source links — Implemented:** open the original GitHub alert for evidence and action.
3. **Secret-value redaction — Implemented:** secret alert values are not normalized, stored, or sent to the browser.
4. **Permission-aware coverage — Implemented:** show when a repository cannot be checked; do not treat unavailable as clean.
5. **Persistent investigation cases — Implemented:** verify an open alert with GitHub before promoting it into a user-owned case.
6. **Case lifecycle — Implemented:** track new, investigating, accepted, and resolved states with activity events.
7. **Human-reviewed work-item links — Implemented:** suggest open same-repository issues and pull requests from title-term overlap; verify on GitHub before saving a confirmed link.
8. **Organization tenants — Planned:** separate teams and repository access boundaries.
9. **Role-based access control — Planned:** enforce owner, admin, analyst, and viewer permissions on the backend.
10. **OIDC SSO — Planned:** support organization identity providers with issuer, state, nonce, and PKCE validation.
11. **SAML SSO — Planned:** support organizations that require SAML federation after OIDC is stable.
12. **SCIM provisioning — Planned:** provision and deprovision members from the organization identity provider.
13. **Separate GitHub App installation — Planned:** keep repository access separate from employee sign-in and scope it per installation.
14. **Verified-domain enrollment — Planned:** bind an identity provider to a verified company domain with admin approval.
15. **Alert deduplication — Planned:** canonical fingerprints for the same upstream finding across syncs and branches.
16. **Cross-source correlation — Planned:** connect a dependency alert, code finding, issue, and pull request when evidence supports the link.
17. **Case assignment — Planned:** assign an owner and team to each investigation.
18. **Response-time targets — Planned:** configure acknowledgement and remediation service targets by severity.
19. **Evidence timeline — Planned:** keep a source-linked history of alert changes, case changes, and analyst decisions.
20. **Analyst notes — Planned:** attach review notes without copying secret values or unnecessary sensitive content.
21. **Explained risk score — Planned:** show the factors, source evidence, and uncertainty behind prioritization.
22. **Exploitability enrichment — Planned:** optionally enrich CVEs with maintained exploit and known-exploitation feeds.
23. **CWE and weakness context — Planned:** present source-provided CWE identifiers and related secure-coding guidance.
24. **Fix guidance — Planned:** show upstream patched versions, code locations, and affected manifests.
25. **Remediation pull requests — Planned:** draft a dependency or code-fix PR only after explicit user approval.
26. **Isolated fix validation — Planned:** run configured checks before presenting a proposed fix as ready.
27. **Post-fix verification — Planned:** refresh the upstream source and close a case only after the finding is confirmed resolved.
28. **Branch-protection posture — Planned:** report repository protection gaps with the exact GitHub evidence and permission limits.
29. **Workflow permission review — Planned:** flag overly broad GitHub Actions token permissions and dangerous trigger patterns.
30. **Secret response playbooks — Planned:** guide credential revocation and rotation without ever displaying the value.
31. **Webhook ingestion — Planned:** ingest findings quickly with signature verification, timestamp checks, and replay protection.
32. **Rate-limit-aware synchronization — Planned:** schedule bounded incremental syncs and surface GitHub API limits.
33. **Replayable security evaluations — Planned:** benchmark normalization, prioritization, and policy behavior on a versioned dataset.
34. **False-positive feedback — Planned:** capture analyst corrections and measure precision changes without silently training on private data.
35. **Security operations metrics — Planned:** calculate acknowledgement time, verified resolution time, reopen rate, and coverage gaps.
36. **Notification routing — Planned:** route assigned cases to configured email or team channels without leaking sensitive alert content.
37. **Tamper-evident audit export — Planned:** export signed, verifiable investigation records for internal review.

## Security operations roadmap

### 1. Finding normalization and ownership

- Give each finding a stable identity based on source, repository, and source alert ID.
- Correlate duplicate alerts and link findings to existing issues and pull requests.
- Preserve the upstream source, timestamps, affected component or code location, and available fix guidance as evidence.
- Never label a repository clean when a source is unavailable, permission denied, or partially paginated.

### 2. Case management

- Create a security case from one or more related findings.
- Track status, owner, due date, severity rationale, risk acceptance, and resolution evidence.
- Keep an append-only timeline of analyst decisions and GitHub changes.
- Show useful queue metrics such as time to acknowledge, time to resolve, and reopened findings.

### 3. Safe remediation

- Draft a dependency update or code-fix pull request for human review.
- Run repository checks before presenting a fix as ready.
- Require explicit approval before opening a PR or changing a finding state.
- Verify the finding is fixed from a fresh upstream result; never equate a merged PR with a verified fix.

### 4. Security operations integrations

- Add webhook ingestion with signature verification and replay protection.
- Add optional notifications to existing team channels.
- Map source-provided CWE or advisory identifiers to relevant standards only when evidence supports the mapping.
- Add a replayable evaluation corpus for alert normalization, prioritization, and safe-action policies.

## Enterprise SSO and organization access

SSO must be built on a tenant and authorization model, not added as another login button to the current single-user data model.

### Architecture sequence

1. Add organizations, memberships, and server-enforced roles (owner, admin, analyst, viewer).
2. Add database migrations and enforce tenant ownership on every repository, issue, case, and audit query.
3. Separate identity-provider login from GitHub repository access. A person signs in with their organization identity and separately connects an approved GitHub App installation.
4. Add standards-based OIDC SSO with issuer allow-listing, state, nonce, PKCE, verified email/domain mapping, and organization-specific policy.
5. Add SCIM provisioning and deprovisioning, then consider SAML for customers whose identity providers require it.

### Security requirements before production SSO

- Replace browser-held app bearer tokens with secure, HttpOnly, same-site cookies and move provider credentials to encrypted server-side storage before a production enterprise launch.
- Validate OAuth/OIDC state and callback origins; store provider secrets in deployment secret storage.
- Remove default production secrets and debug mode; enforce tenant membership in the backend rather than relying on the UI.
- Require least-privilege GitHub App permissions and make installation scope visible to organization admins.
- Record authentication, membership, permission, and security-response events in an auditable log.

## Product guardrails

- AI may summarize and recommend; deterministic authorization and policy code controls actions.
- Security findings always show their source and evidence.
- Secret values are never sent to the browser or an AI model.
- No exploit execution, silent alert dismissal, automatic merge, or unverified remediation.
- Show uncertainty and missing data directly in the interface.

