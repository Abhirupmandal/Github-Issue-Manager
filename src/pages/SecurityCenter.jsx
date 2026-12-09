import { useCallback, useEffect, useMemo, useState } from 'react'
import { ExternalLink, Loader2, PackageCheck, RefreshCw, ShieldAlert, ShieldCheck, ShieldQuestion } from 'lucide-react'
import Header from '../components/Header'
import Sidebar from '../components/Sidebar'
import { API_BASE } from '../config'

const severityStyle = severity => {
  const colors = {
    critical: 'var(--accent-pink)',
    high: 'var(--accent-orange)',
    moderate: 'var(--accent-yellow)',
    medium: 'var(--accent-yellow)',
    low: 'var(--accent-green)',
  }
  return colors[severity?.toLowerCase()] || 'var(--text-muted)'
}

export default function SecurityCenter() {
  const [alerts, setAlerts] = useState([])
  const [repositories, setRepositories] = useState([])
  const [cases, setCases] = useState([])
  const [loading, setLoading] = useState(true)
  const [creatingCase, setCreatingCase] = useState({})
  const [relatedWork, setRelatedWork] = useState({})
  const [loadingRelated, setLoadingRelated] = useState({})
  const [linkingWork, setLinkingWork] = useState({})
  const [notice, setNotice] = useState('')
  const [filter, setFilter] = useState('all')
  const [source, setSource] = useState('dependabot')

  const loadAlerts = useCallback(async selectedSource => {
    const token = localStorage.getItem('gh_token')
    setAlerts([])
    setRepositories([])
    if (!token) {
      setNotice('Sign in with GitHub to review repository security alerts.')
      setLoading(false)
      return
    }

    setLoading(true)
    setNotice('')
    try {
      const response = await fetch(`${API_BASE}/api/security/alerts?source=${encodeURIComponent(selectedSource)}`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      const data = await response.json()
      if (response.status === 401) {
        localStorage.removeItem('gh_token')
        setNotice('Your session expired. Sign in again to continue.')
        return
      }
      if (!response.ok) throw new Error(data.error || 'Could not load security alerts.')
      setAlerts(Array.isArray(data.alerts) ? data.alerts : [])
      setRepositories(Array.isArray(data.repositories) ? data.repositories : [])
      const casesResponse = await fetch(`${API_BASE}/api/security/cases`, { headers: { Authorization: `Bearer ${token}` } })
      if (casesResponse.ok) {
        const caseData = await casesResponse.json()
        setCases(Array.isArray(caseData) ? caseData : [])
      }
      const limitNotice = data.repositories_total > data.repositories_checked
        ? `Showing the first ${data.repositories_checked} of ${data.repositories_total} monitored repositories. Reduce the monitored repository list to review the rest.`
        : ''
      setNotice([data.notice, limitNotice].filter(Boolean).join(' '))
    } catch (error) {
      setNotice(error.message || 'Could not load security alerts.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadAlerts(source) }, [loadAlerts, source])

  const createCase = async alert => {
    setCreatingCase(prev => ({ ...prev, [alert.id]: true }))
    try {
      const token = localStorage.getItem('gh_token')
      const response = await fetch(`${API_BASE}/api/security/cases`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ source: alert.source, repository: alert.repository, alert_number: alert.number }),
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Could not create security case.')
      setCases(prev => [data.case, ...prev.filter(item => item.id !== data.case.id)])
      setNotice(data.existing ? 'This finding already has a case.' : 'Security case created from the verified GitHub alert.')
    } catch (error) {
      setNotice(error.message || 'Could not create security case.')
    } finally {
      setCreatingCase(prev => ({ ...prev, [alert.id]: false }))
    }
  }

  const updateCaseStatus = async (securityCase, status) => {
    try {
      const response = await fetch(`${API_BASE}/api/security/cases/${securityCase.id}`, {
        method: 'PATCH',
        headers: { Authorization: `Bearer ${localStorage.getItem('gh_token')}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Could not update case status.')
      setCases(prev => prev.map(item => item.id === data.case.id ? data.case : item))
    } catch (error) {
      setNotice(error.message || 'Could not update case status.')
    }
  }

  const findRelatedWork = async securityCase => {
    setLoadingRelated(prev => ({ ...prev, [securityCase.id]: true }))
    try {
      const response = await fetch(`${API_BASE}/api/security/cases/${securityCase.id}/related-work`, {
        headers: { Authorization: `Bearer ${localStorage.getItem('gh_token')}` },
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Could not find related GitHub work.')
      setRelatedWork(prev => ({ ...prev, [securityCase.id]: data }))
    } catch (error) {
      setNotice(error.message || 'Could not find related GitHub work.')
    } finally {
      setLoadingRelated(prev => ({ ...prev, [securityCase.id]: false }))
    }
  }

  const confirmRelatedWork = async (securityCase, candidate) => {
    setLinkingWork(prev => ({ ...prev, [securityCase.id]: true }))
    try {
      const response = await fetch(`${API_BASE}/api/security/cases/${securityCase.id}/related-work`, {
        method: 'PUT',
        headers: { Authorization: `Bearer ${localStorage.getItem('gh_token')}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ number: candidate.number }),
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Could not link the GitHub work item.')
      setCases(prev => prev.map(item => item.id === data.case.id ? data.case : item))
      setRelatedWork(prev => ({ ...prev, [securityCase.id]: null }))
      setNotice(`Linked GitHub ${data.case.linked_work_item_kind === 'pull_request' ? 'pull request' : 'issue'} #${data.case.linked_work_item_number}.`)
    } catch (error) {
      setNotice(error.message || 'Could not link the GitHub work item.')
    } finally {
      setLinkingWork(prev => ({ ...prev, [securityCase.id]: false }))
    }
  }

  const removeRelatedWork = async securityCase => {
    try {
      const response = await fetch(`${API_BASE}/api/security/cases/${securityCase.id}/related-work`, {
        method: 'DELETE', headers: { Authorization: `Bearer ${localStorage.getItem('gh_token')}` },
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Could not remove the link.')
      setCases(prev => prev.map(item => item.id === data.case.id ? data.case : item))
    } catch (error) { setNotice(error.message || 'Could not remove the link.') }
  }

  const visibleAlerts = useMemo(() => filter === 'all'
    ? alerts
    : alerts.filter(alert => alert.severity?.toLowerCase() === filter), [alerts, filter])

  const counts = useMemo(() => alerts.reduce((result, alert) => {
    const severity = alert.severity?.toLowerCase() || 'unknown'
    result[severity] = (result[severity] || 0) + 1
    return result
  }, {}), [alerts])

  const needsAccess = repositories.filter(repo => repo.status === 'permission_required')
  const unavailable = repositories.filter(repo => repo.status === 'unavailable')
  const failed = repositories.filter(repo => repo.status === 'error')
  const truncated = repositories.filter(repo => repo.truncated)
  const casesByFinding = useMemo(() => Object.fromEntries(cases.map(item => [item.finding_id, item])), [cases])

  return <div className="app-layout">
    <Sidebar />
    <div className="main-content">
      <Header
        title="Security Center"
        subtitle="Review vulnerability and secret exposure findings across monitored repositories"
        actions={<button className="btn btn-secondary" onClick={() => loadAlerts(source)} disabled={loading} style={{ gap: 8 }}><RefreshCw size={14} className={loading ? 'spin' : ''} /> Refresh</button>}
      />
      <div className="page-container" style={{ maxWidth: 1120 }}>
        <div className="card" style={{ display: 'flex', gap: 12, alignItems: 'flex-start', padding: 18, marginBottom: 18, borderColor: '#58a6ff33', background: 'linear-gradient(120deg, #58a6ff0c, #a371f70a)' }}>
          <ShieldCheck size={20} color="var(--accent-blue)" />
          <div style={{ color: 'var(--text-secondary)', fontSize: 13, lineHeight: 1.6 }}>
            <strong style={{ color: 'var(--text-primary)' }}>Evidence from GitHub security tools.</strong> Findings come from GitHub’s repository alert APIs. IssueAgent does not run scans or change, dismiss, or fix alerts from this page.
          </div>
        </div>

        {notice && <div role="status" className="card" style={{ padding: 14, marginBottom: 16, color: 'var(--text-secondary)', fontSize: 13 }}>{notice}</div>}

        <div className="triage-metrics" style={{ display: 'grid', gridTemplateColumns: 'repeat(4, minmax(0, 1fr))', gap: 12, marginBottom: 18 }}>
          {[
            { label: 'Open findings', value: alerts.length, icon: ShieldAlert, color: 'var(--accent-blue)' },
            { label: 'Critical', value: counts.critical || 0, icon: ShieldAlert, color: severityStyle('critical') },
            { label: 'High', value: counts.high || 0, icon: ShieldAlert, color: severityStyle('high') },
            { label: 'Repositories checked', value: repositories.filter(repo => repo.status === 'ok').length, icon: ShieldCheck, color: 'var(--accent-green)' },
          ].map(item => <div key={item.label} className="card" style={{ padding: 16, display: 'flex', alignItems: 'center', gap: 12 }}><item.icon size={18} color={item.color} /><div><div style={{ fontSize: 20, fontWeight: 800 }}>{loading ? '—' : item.value}</div><div style={{ color: 'var(--text-muted)', fontSize: 12 }}>{item.label}</div></div></div>)}
        </div>

        <section className="card" style={{ padding: 18, marginBottom: 18 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 12, flexWrap: 'wrap' }}>
            <div><h2 style={{ margin: 0, fontSize: 15 }}>Security cases</h2><div style={{ marginTop: 4, color: 'var(--text-muted)', fontSize: 12 }}>Verified GitHub findings promoted into an owned investigation queue.</div></div>
            <span style={{ color: 'var(--accent-blue)', fontWeight: 700, fontSize: 12 }}>{cases.filter(item => item.status !== 'resolved').length} active</span>
          </div>
          {cases.length === 0 ? <div style={{ padding: '16px 4px', color: 'var(--text-muted)', fontSize: 12 }}>Create a case from a finding below to track investigation and resolution.</div> : <div style={{ display: 'grid', gap: 9 }}>
            {cases.map(item => <div key={item.id} style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', padding: '10px 12px', background: 'var(--bg-secondary)', border: '1px solid var(--border-color)', borderRadius: 9 }}>
              <span style={{ color: severityStyle(item.severity), fontSize: 10, fontWeight: 800, textTransform: 'uppercase' }}>{item.severity === 'unknown' ? 'Unrated' : item.severity}</span>
              <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>{item.source.replaceAll('_', ' ')}</span>
              <span style={{ flex: 1, minWidth: 180, fontSize: 12, fontWeight: 600 }}>{item.repository} · {item.title}</span>
              {item.evidence_url && <a href={item.evidence_url} target="_blank" rel="noreferrer" aria-label="Open source finding" style={{ color: 'var(--accent-blue)', display: 'inline-flex' }}><ExternalLink size={14} /></a>}
              {item.linked_work_item_url
                ? <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 11 }}><a href={item.linked_work_item_url} target="_blank" rel="noreferrer" style={{ color: 'var(--accent-blue)' }}>Linked {item.linked_work_item_kind === 'pull_request' ? 'PR' : 'issue'} #{item.linked_work_item_number}: {item.linked_work_item_title}</a><button className="btn btn-secondary" onClick={() => removeRelatedWork(item)} style={{ padding: '4px 7px', fontSize: 10 }}>Unlink</button></span>
                : <button className="btn btn-secondary" onClick={() => findRelatedWork(item)} disabled={loadingRelated[item.id]} style={{ padding: '5px 8px', fontSize: 11 }}>{loadingRelated[item.id] ? 'Searching…' : 'Find related work'}</button>}
              <select aria-label={`Case ${item.id} status`} value={item.status} onChange={event => updateCaseStatus(item, event.target.value)} style={{ color: 'var(--text-primary)', background: 'var(--bg-card)', border: '1px solid var(--border-color)', borderRadius: 6, padding: '5px 8px', fontSize: 11 }}>
                {['new', 'investigating', 'accepted', 'resolved'].map(status => <option key={status} value={status}>{status}</option>)}
              </select>
              {relatedWork[item.id] && <div style={{ flexBasis: '100%', display: 'grid', gap: 7, paddingTop: 8 }}>
                {relatedWork[item.id].truncated && <div style={{ color: 'var(--text-muted)', fontSize: 11 }}>GitHub returned more than 100 open work items; these suggestions use the latest 100.</div>}
                {relatedWork[item.id].candidates.length === 0
                  ? <div style={{ color: 'var(--text-muted)', fontSize: 11 }}>No likely links found from matching terms. <a href={`https://github.com/${encodeURIComponent(item.repository).replace('%2F', '/')}/issues?q=${encodeURIComponent(item.title)}`} target="_blank" rel="noreferrer" style={{ color: 'var(--accent-blue)' }}>Search this repository on GitHub</a>.</div>
                  : relatedWork[item.id].candidates.map(candidate => <div key={candidate.number} style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', padding: '8px 10px', border: '1px solid var(--border-color)', borderRadius: 7, fontSize: 11 }}>
                    <span style={{ color: 'var(--text-secondary)', flex: 1, minWidth: 180 }}>{candidate.kind === 'pull_request' ? 'PR' : 'Issue'} #{candidate.number}: {candidate.title}<br /><span style={{ color: 'var(--text-muted)' }}>Matched terms: {candidate.evidence.join(', ')}</span></span>
                    <a href={candidate.html_url} target="_blank" rel="noreferrer" aria-label="Review suggested GitHub work item" style={{ color: 'var(--accent-blue)' }}><ExternalLink size={13} /></a>
                    <button className="btn btn-secondary" onClick={() => confirmRelatedWork(item, candidate)} disabled={linkingWork[item.id]} style={{ padding: '5px 8px', fontSize: 10 }}>{linkingWork[item.id] ? 'Verifying…' : 'Confirm link'}</button>
                  </div>)}
                <button className="btn btn-secondary" onClick={() => setRelatedWork(prev => ({ ...prev, [item.id]: null }))} style={{ justifySelf: 'start', padding: '4px 8px', fontSize: 10 }}>Dismiss suggestions</button>
              </div>}
            </div>)}
          </div>}
        </section>

        {(needsAccess.length > 0 || unavailable.length > 0 || failed.length > 0 || truncated.length > 0) && <div className="card" style={{ padding: 16, marginBottom: 16, borderColor: `${severityStyle('moderate')}55` }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 700, marginBottom: 8 }}><ShieldQuestion size={16} color={severityStyle('moderate')} /> Some repositories need attention</div>
          <div style={{ display: 'grid', gap: 7 }}>
            {[...needsAccess, ...unavailable, ...failed].map((repo, index) => <div key={`${repo.name}-${index}`} style={{ fontSize: 12, color: 'var(--text-secondary)' }}><strong>{repo.name}:</strong> {repo.message}</div>)}
            {truncated.map(repo => <div key={`${repo.name}-truncated`} style={{ fontSize: 12, color: 'var(--text-secondary)' }}><strong>{repo.name}:</strong> Showing the first 100 alerts. GitHub reports another page of results.</div>)}
          </div>
          {needsAccess.length > 0 && <div style={{ marginTop: 10, color: 'var(--text-muted)', fontSize: 12 }}>The current GitHub OAuth authorization may need security alert access. Reconnect after updating the OAuth app scope to include <code>security_events</code>.</div>}
        </div>}

        <div className="triage-toolbar" style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
          {[
            ['dependabot', 'Dependencies'],
            ['code_scanning', 'Code scanning'],
            ['secret_scanning', 'Secret scanning'],
          ].map(([value, label]) => <button key={value} onClick={() => { setSource(value); setFilter('all') }} className="btn btn-secondary" style={{ fontSize: 12, color: source === value ? 'var(--accent-blue)' : undefined, borderColor: source === value ? '#58a6ff66' : undefined }}>{label}</button>)}
        </div>

        <div className="triage-toolbar" style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
          {['all', 'critical', 'high', 'moderate', 'low', 'unknown'].map(value => <button key={value} onClick={() => setFilter(value)} className="btn btn-secondary" style={{ fontSize: 12, color: filter === value ? 'var(--accent-blue)' : undefined, borderColor: filter === value ? '#58a6ff66' : undefined, textTransform: 'capitalize' }}>{value === 'all' ? `All (${alerts.length})` : `${value === 'unknown' ? 'Unrated' : value} (${counts[value] || 0})`}</button>)}
        </div>

        <div style={{ display: 'grid', gap: 12 }}>
          {loading && <div className="card" style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}><Loader2 className="spin" size={20} /></div>}
          {!loading && visibleAlerts.map(alert => <article key={alert.id} className="card" style={{ padding: 18 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 14, flexWrap: 'wrap', alignItems: 'flex-start' }}>
              <div style={{ minWidth: 0, flex: 1 }}>
                <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 8 }}>
                  <span style={{ color: severityStyle(alert.severity), border: `1px solid ${severityStyle(alert.severity)}66`, borderRadius: 999, padding: '3px 9px', fontSize: 10, fontWeight: 800, textTransform: 'uppercase' }}>{alert.severity === 'unknown' ? 'Unrated' : alert.severity}</span>
                  <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>{alert.repository}</span>
                  {alert.ghsa_id && <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>{alert.ghsa_id}</span>}
                  {alert.cve_id && <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>{alert.cve_id}</span>}
                </div>
                <h3 style={{ margin: '0 0 6px', fontSize: 15 }}>{alert.package} <span style={{ color: 'var(--text-muted)', fontSize: 12, fontWeight: 400 }}>· {alert.ecosystem}</span></h3>
                <p style={{ margin: 0, color: 'var(--text-secondary)', fontSize: 13, lineHeight: 1.55 }}>{alert.summary}</p>
                {alert.detail && <p style={{ margin: '7px 0 0', color: 'var(--text-muted)', fontSize: 12, lineHeight: 1.5 }}>{alert.detail}</p>}
                <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', marginTop: 12, color: 'var(--text-muted)', fontSize: 11 }}>
                  {alert.vulnerable_range && <span>Vulnerable: {alert.vulnerable_range}</span>}
                  {alert.first_patched_version && <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: 'var(--accent-green)' }}><PackageCheck size={13} /> Fixed in {alert.first_patched_version}</span>}
                  {alert.manifest_path && <span>{alert.manifest_path}</span>}
                  {Number.isInteger(alert.line) && <span>Line {alert.line}</span>}
                  {alert.validity && <span>Credential validity: {alert.validity}</span>}
                  {alert.publicly_leaked && <span style={{ color: 'var(--accent-pink)', fontWeight: 700 }}>Publicly leaked</span>}
                </div>
              </div>
              {alert.html_url && <a href={alert.html_url} target="_blank" rel="noreferrer" className="btn btn-secondary" style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 12 }}>Review on GitHub <ExternalLink size={13} /></a>}
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 12 }}>
              {casesByFinding[alert.id]
                ? <span style={{ color: 'var(--accent-green)', fontSize: 11, fontWeight: 700 }}>Case #{casesByFinding[alert.id].id} · {casesByFinding[alert.id].status}</span>
                : <button className="btn btn-secondary" onClick={() => createCase(alert)} disabled={creatingCase[alert.id]} style={{ fontSize: 11 }}>{creatingCase[alert.id] ? 'Verifying with GitHub…' : 'Create investigation case'}</button>}
            </div>
          </article>)}
          {!loading && alerts.length > 0 && visibleAlerts.length === 0 && <div className="card" style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>No {filter} severity alerts.</div>}
          {!loading && alerts.length === 0 && repositories.length > 0 && repositories.every(repo => repo.status === 'ok') && <div className="card" style={{ padding: 40, textAlign: 'center' }}><ShieldCheck size={28} color="var(--accent-green)" style={{ marginBottom: 10 }} /><div style={{ fontWeight: 700, marginBottom: 5 }}>No open findings in this source</div><div style={{ color: 'var(--text-muted)', fontSize: 13 }}>GitHub returned no open alerts for the repositories checked.</div></div>}
          {!loading && repositories.length === 0 && !notice && <div className="card" style={{ padding: 40, textAlign: 'center' }}><ShieldQuestion size={28} color="var(--text-muted)" style={{ marginBottom: 10 }} /><div style={{ fontWeight: 700, marginBottom: 5 }}>No monitored repositories yet</div><div style={{ color: 'var(--text-muted)', fontSize: 13 }}>Select GitHub repositories first, then return here to review their security alerts.</div></div>}
        </div>
      </div>
    </div>
  </div>
}
