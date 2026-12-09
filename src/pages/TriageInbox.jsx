import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { AlertTriangle, Check, CheckCheck, CircleDot, ExternalLink, Loader2, RefreshCw, Search, Sparkles, Tag, X } from 'lucide-react'
import Header from '../components/Header'
import Sidebar from '../components/Sidebar'
import { API_BASE } from '../config'

const getDecisions = () => {
  const account = localStorage.getItem('gh_username') || 'guest'
  try { return JSON.parse(localStorage.getItem(`issueagent_triage_decisions:${account}`) || '{}') } catch { return {} }
}
const issueKey = issue => `${issue.repository?.full_name || issue.repository_url?.split('/').slice(-2).join('/')}#${issue.number}`
const repoName = issue => issue.repository?.full_name || issue.repository_url?.split('/').slice(-2).join('/') || ''
const issueSnapshot = issue => `${issue.title || ''}\u0000${issue.body || ''}`
const confidenceColor = value => value >= 80 ? 'var(--accent-green)' : value >= 55 ? 'var(--accent-yellow)' : 'var(--accent-orange)'

export default function TriageInbox() {
  const navigate = useNavigate()
  const [issues, setIssues] = useState([])
  const [analyses, setAnalyses] = useState({})
  const [decisions, setDecisions] = useState(getDecisions)
  const [selected, setSelected] = useState([])
  const [loading, setLoading] = useState(true)
  const [analyzing, setAnalyzing] = useState({})
  const [applying, setApplying] = useState({})
  const [batchApplying, setBatchApplying] = useState(false)
  const [notice, setNotice] = useState('')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('needs-review')

  const fetchIssues = useCallback(async () => {
    setLoading(true)
    try {
      const token = localStorage.getItem('gh_token')
      if (!token) { navigate('/login'); return }
      const response = await fetch(`${API_BASE}/api/issues?state=open&per_page=30`, { headers: { Authorization: `Bearer ${token}` } })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Could not load GitHub issues')
      setIssues(Array.isArray(data) ? data.filter(issue => !issue.pull_request) : [])
    } catch (error) {
      setNotice(error.message)
    } finally { setLoading(false) }
  }, [navigate])

  useEffect(() => { fetchIssues() }, [fetchIssues])
  useEffect(() => {
    const account = localStorage.getItem('gh_username') || 'guest'
    localStorage.setItem(`issueagent_triage_decisions:${account}`, JSON.stringify(decisions))
  }, [decisions])

  const hasCurrentDecision = issue => {
    const decision = decisions[issueKey(issue)]
    return Boolean(decision && (!decision.issueSnapshot || decision.issueSnapshot === issueSnapshot(issue)))
  }

  const visibleIssues = useMemo(() => issues.filter(issue => {
    const reviewed = hasCurrentDecision(issue)
    if (filter === 'needs-review' && reviewed) return false
    if (filter === 'reviewed' && !reviewed) return false
    const haystack = `${issue.title} ${repoName(issue)}`.toLowerCase()
    return haystack.includes(query.toLowerCase())
  }), [issues, decisions, filter, query])

  const analyze = async issue => {
    const key = issueKey(issue)
    if (analyses[key]?.issueSnapshot === issueSnapshot(issue) || analyzing[key]) return
    setAnalyzing(prev => ({ ...prev, [key]: true }))
    try {
      const token = localStorage.getItem('gh_token')
      const response = await fetch(`${API_BASE}/api/analyze-issue`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ number: issue.number, repo_full_name: repoName(issue), title: issue.title, body: issue.body })
      })
      const data = await response.json()
      if (!response.ok || data.error) throw new Error(data.error || 'Analysis failed')
      setAnalyses(prev => ({ ...prev, [key]: { ...data, confidence: Number(data.confidence) || 60, issueSnapshot: issueSnapshot(issue) } }))
    } catch (error) { setNotice(`${key}: ${error.message}`) }
    finally { setAnalyzing(prev => ({ ...prev, [key]: false })) }
  }

  const analyzeAll = async () => {
    for (const issue of visibleIssues) await analyze(issue)
  }

  const applySuggestion = async (issue, { quiet = false } = {}) => {
    const key = issueKey(issue)
    const suggestion = analyses[key]
    if (!suggestion?.label) return
    setApplying(prev => ({ ...prev, [key]: true }))
    try {
      const response = await fetch(`${API_BASE}/api/triage/${repoName(issue)}/${issue.number}/apply-label`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${localStorage.getItem('gh_token')}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ label: suggestion.label })
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'Could not apply label')
      setDecisions(prev => ({ ...prev, [key]: { status: 'approved', label: suggestion.label, at: new Date().toISOString(), issueSnapshot: issueSnapshot(issue) } }))
      setSelected(prev => prev.filter(value => value !== key))
      if (!quiet) setNotice(`Applied “${suggestion.label}” to ${key}`)
      return true
    } catch (error) {
      if (!quiet) setNotice(`${key}: ${error.message}`)
      return false
    }
    finally { setApplying(prev => ({ ...prev, [key]: false })) }
  }

  const dismiss = issue => {
    const key = issueKey(issue)
    setDecisions(prev => ({ ...prev, [key]: { status: 'skipped', at: new Date().toISOString(), issueSnapshot: issueSnapshot(issue) } }))
    setSelected(prev => prev.filter(value => value !== key))
  }

  const selectedIssues = visibleIssues.filter(issue => selected.includes(issueKey(issue)))
  const approveSelected = async () => {
    const ready = selectedIssues.filter(issue => {
      const analysis = analyses[issueKey(issue)]
      return analysis?.label && analysis.issueSnapshot === issueSnapshot(issue)
    })
    if (!ready.length) { setNotice('Analyze selected issues before applying suggestions.'); return }
    setBatchApplying(true)
    try {
      let succeeded = 0
      for (const issue of ready) if (await applySuggestion(issue, { quiet: true })) succeeded += 1
      const failed = ready.length - succeeded
      setNotice(failed ? `Batch complete: ${succeeded} applied, ${failed} failed. Failed items remain available to retry.` : `Batch complete: all ${succeeded} labels were applied.`)
    } finally { setBatchApplying(false) }
  }

  const toggleSelected = (key, checked) => setSelected(prev => checked ? [...new Set([...prev, key])] : prev.filter(value => value !== key))

  return <div className="app-layout"><Sidebar /><div className="main-content">
    <Header title="Triage Inbox" subtitle="Review AI suggestions before they touch GitHub" actions={<button className="btn btn-secondary" onClick={fetchIssues} disabled={loading} style={{ gap: 8 }}><RefreshCw size={14} className={loading ? 'spin' : ''} /> Refresh</button>} />
    <div className="page-container" style={{ maxWidth: 1120 }}>
      <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
        <div className="triage-metrics" style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 12, marginBottom: 20 }}>
          {[
            { label: 'Needs review', value: issues.filter(issue => !hasCurrentDecision(issue)).length, icon: AlertTriangle, color: 'var(--accent-yellow)' },
            { label: 'Analyzed', value: issues.filter(issue => analyses[issueKey(issue)]?.issueSnapshot === issueSnapshot(issue)).length, icon: Sparkles, color: 'var(--accent-blue)' },
            { label: 'Reviewed', value: issues.filter(hasCurrentDecision).length, icon: CheckCheck, color: 'var(--accent-green)' },
          ].map(item => <div key={item.label} className="card" style={{ padding: 16, display: 'flex', alignItems: 'center', gap: 12 }}><item.icon size={18} color={item.color} /><div><div style={{ fontSize: 20, fontWeight: 800 }}>{item.value}</div><div style={{ color: 'var(--text-muted)', fontSize: 12 }}>{item.label}</div></div></div>)}
        </div>

        <div className="card" style={{ padding: 18, marginBottom: 16, borderColor: '#58a6ff33', background: 'linear-gradient(120deg, #58a6ff0c, #a371f70a)' }}>
        <div className="triage-callout" style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}><div style={{ padding: 9, borderRadius: 10, background: '#58a6ff1a' }}><Sparkles size={18} color="var(--accent-blue)" /></div><div style={{ flex: 1 }}><div style={{ fontWeight: 700, marginBottom: 5 }}>Human reviewed by design</div><div style={{ color: 'var(--text-secondary)', fontSize: 13, lineHeight: 1.6 }}>IssueAgent proposes a label and explains its reasoning. Nothing is changed on GitHub until you approve it. Review decisions stay on this browser for this account; edits to an issue’s title or description bring it back for review.</div></div><button className="btn btn-primary" onClick={analyzeAll} disabled={loading || visibleIssues.length === 0} style={{ whiteSpace: 'nowrap', gap: 8 }}><Sparkles size={14} /> Analyze queue</button></div>
        </div>

        {notice && <div role="status" style={{ marginBottom: 14, padding: '10px 14px', borderRadius: 9, border: '1px solid var(--border-color)', color: 'var(--text-secondary)', fontSize: 13, display: 'flex', justifyContent: 'space-between', gap: 10 }}>{notice}<button onClick={() => setNotice('')} aria-label="Dismiss message" style={{ background: 'none', border: 0, color: 'inherit', cursor: 'pointer' }}><X size={15} /></button></div>}

        <div className="triage-toolbar" style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginBottom: 14 }}>
          <div style={{ display: 'flex', gap: 6 }}>{[['needs-review', 'Needs review'], ['reviewed', 'Reviewed'], ['all', 'All']].map(([value, label]) => <button key={value} onClick={() => setFilter(value)} className="btn btn-secondary" style={{ fontSize: 12, color: filter === value ? 'var(--accent-blue)' : undefined, borderColor: filter === value ? '#58a6ff66' : undefined }}>{label}</button>)}</div>
          <label style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8, minWidth: 190, padding: '8px 10px', background: 'var(--bg-secondary)', border: '1px solid var(--border-color)', borderRadius: 9 }}><Search size={14} color="var(--text-muted)" /><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search issues or repos" style={{ color: 'var(--text-primary)', background: 'transparent', border: 0, outline: 0, width: '100%', font: 'inherit', fontSize: 12 }} /></label>
        </div>

        {selected.length > 0 && <div className="triage-selection-bar" style={{ position: 'sticky', top: 76, zIndex: 5, padding: '10px 14px', marginBottom: 10, background: 'var(--bg-card)', border: '1px solid #58a6ff66', borderRadius: 10, display: 'flex', alignItems: 'center', gap: 12, boxShadow: '0 8px 24px #0004' }}><span style={{ fontSize: 13, fontWeight: 600 }}>{selected.length} selected</span><button className="btn btn-primary" onClick={approveSelected} disabled={batchApplying} style={{ gap: 7, fontSize: 12 }}>{batchApplying ? <Loader2 size={14} className="spin" /> : <Check size={14} />}{batchApplying ? ' Applying…' : ' Apply analyzed labels'}</button><button className="btn btn-secondary" onClick={() => setSelected([])} disabled={batchApplying} style={{ fontSize: 12 }}>Clear selection</button></div>}

        <div style={{ display: 'grid', gap: 12 }}>
          {loading ? <div className="card" style={{ padding: 34, textAlign: 'center', color: 'var(--text-muted)' }}><Loader2 className="spin" size={20} /></div> : visibleIssues.map((issue, index) => {
            const key = issueKey(issue), analysis = analyses[key]?.issueSnapshot === issueSnapshot(issue) ? analyses[key] : null, decision = hasCurrentDecision(issue) ? decisions[key] : null
            const repo = repoName(issue), parts = repo.split('/')
            return <motion.article key={key} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(index * 0.025, 0.2) }} className="card" style={{ padding: 18, borderColor: selected.includes(key) ? '#58a6ff77' : undefined }}>
              <div className="triage-issue-layout" style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
                {!decision && <input aria-label={`Select ${key}`} type="checkbox" checked={selected.includes(key)} onChange={event => toggleSelected(key, event.target.checked)} style={{ marginTop: 5, accentColor: '#58a6ff' }} />}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 7 }}><CircleDot size={14} color="var(--accent-green)" /><span style={{ color: 'var(--text-muted)', fontSize: 12 }}>{repo} · #{issue.number}</span>{issue.created_at && <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>opened {new Date(issue.created_at).toLocaleDateString()}</span>}{decision && <span style={{ fontSize: 11, color: decision.status === 'approved' ? 'var(--accent-green)' : 'var(--text-muted)' }}>{decision.status === 'approved' ? `Applied “${decision.label}”` : 'Skipped'}</span>}</div>
                  <button onClick={() => navigate(`/issues/${parts[0]}/${parts[1]}/${issue.number}`)} style={{ border: 0, background: 'none', padding: 0, color: 'var(--text-primary)', textAlign: 'left', font: 'inherit', fontWeight: 700, fontSize: 15, cursor: 'pointer' }}>{issue.title}</button>
                  <p style={{ marginTop: 8, color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.55 }}>{(issue.body || 'No description provided.').slice(0, 220)}{issue.body?.length > 220 ? '…' : ''}</p>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 10 }}>{issue.labels?.map(label => <span key={label.id || label.name} className="badge" style={{ fontSize: 10 }}>{label.name}</span>)}<a href={issue.html_url} target="_blank" rel="noreferrer" style={{ display: 'inline-flex', gap: 4, alignItems: 'center', color: 'var(--text-muted)', textDecoration: 'none', fontSize: 11 }}>Open on GitHub <ExternalLink size={11} /></a></div>
                  {analysis && <div style={{ marginTop: 14, padding: 14, background: 'var(--bg-tertiary)', border: '1px solid var(--border-color)', borderRadius: 10 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 9 }}><Sparkles size={14} color="var(--accent-purple)" /><strong style={{ fontSize: 12 }}>AI recommendation</strong><span style={{ marginLeft: 'auto', fontSize: 11, color: confidenceColor(analysis.confidence), fontWeight: 700 }}>{analysis.confidence}% confidence</span></div>
                    <p style={{ color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.55 }}>{analysis.rationale || analysis.summary || 'Suggested based on issue content.'}</p>
                    {analysis.summary && analysis.rationale && <p style={{ color: 'var(--text-muted)', fontSize: 11, lineHeight: 1.5, marginTop: 6 }}>Summary: {analysis.summary}</p>}
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginTop: 11 }}><span style={{ display: 'inline-flex', gap: 6, alignItems: 'center', padding: '5px 9px', background: '#58a6ff12', borderRadius: 7, color: 'var(--accent-blue)', fontSize: 11 }}><Tag size={12} /> {analysis.label || 'No label suggested'}</span><span style={{ color: 'var(--text-muted)', fontSize: 11, textTransform: 'capitalize' }}>Priority: {analysis.priority || 'unknown'}</span>{analysis.suggested_action && <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>Next: {analysis.suggested_action}</span>}</div>
                  </div>}
                  {decision?.status === 'approved' && <div style={{ marginTop: 12, color: 'var(--accent-green)', fontSize: 12, display: 'flex', gap: 6, alignItems: 'center' }}><Check size={14} /> Label applied and recorded in Activity Log</div>}
                </div>
                {!decision && <div className="triage-issue-actions" style={{ display: 'flex', flexDirection: 'column', gap: 7, minWidth: 142 }}>
                  {!analysis && <button className="btn btn-secondary" onClick={() => analyze(issue)} disabled={analyzing[key]} style={{ fontSize: 12, gap: 7 }}>{analyzing[key] ? <Loader2 size={13} className="spin" /> : <Sparkles size={13} />} Analyze</button>}
                  {analysis && <button className="btn btn-primary" onClick={() => applySuggestion(issue)} disabled={applying[key] || !analysis.label} style={{ fontSize: 12, gap: 7 }}>{applying[key] ? <Loader2 size={13} className="spin" /> : <Check size={13} />} Apply label</button>}
                  <button className="btn btn-secondary" onClick={() => dismiss(issue)} style={{ fontSize: 12 }}>Skip for now</button>
                </div>}
              </div>
            </motion.article>
          })}
          {!loading && visibleIssues.length === 0 && <div className="card" style={{ padding: 44, textAlign: 'center' }}><CheckCheck size={28} color="var(--accent-green)" style={{ marginBottom: 10 }} /><div style={{ fontWeight: 700, marginBottom: 5 }}>{filter === 'needs-review' ? 'Inbox clear' : 'No issues match this view'}</div><div style={{ color: 'var(--text-muted)', fontSize: 13 }}>Refresh to check GitHub for new open issues.</div></div>}
        </div>
      </motion.div>
    </div>
  </div></div>
}
