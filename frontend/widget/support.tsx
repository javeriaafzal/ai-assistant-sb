import { useRef, useState } from 'react'
import type { CommerceRequest } from './commerce'

export function Support({ api, contact }: { api: CommerceRequest; contact?: string }) {
  const [reason, setReason] = useState('unknown_information')
  const [summary, setSummary] = useState('')
  const [consent, setConsent] = useState(false)
  const [share, setShare] = useState(false)
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const key = useRef<{ fingerprint: string; id: string } | null>(null)

  async function send() {
    const payload = { reason, summary: summary.trim(), consent, share_contact: share, contact: share && email.trim() ? email.trim() : null }
    const fingerprint = JSON.stringify(payload)
    if (key.current?.fingerprint !== fingerprint) key.current = { fingerprint, id: crypto.randomUUID() }
    setBusy(true); setError('')
    try {
      const reply = await api<{ id: string }>('/v1/escalations', payload, 'POST', key.current.id)
      setStatus('Support request received. Reference ' + reply.id)
      setConsent(false); setSummary(''); setEmail(''); setShare(false)
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  async function outcome(value: 'resolved' | 'unresolved') {
    setBusy(true); setError('')
    try { await api('/v1/outcomes', { outcome: value }); setStatus('Feedback recorded.') }
    catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  return <div className="messages commerce" aria-label="Support request">
    <h2>Support</h2>
    <label>Reason<select value={reason} onChange={e => setReason(e.target.value)}>
      <option value="unknown_information">Missing information</option>
      <option value="custom_request">Custom request</option>
      <option value="complaint">Complaint</option>
      <option value="refund_question">Refund question</option>
      <option value="other">Other</option>
    </select></label>
    <label>Summary<textarea maxLength={500} value={summary} onChange={e => setSummary(e.target.value)} /></label>
    <p>Use fictional details. The owner can read your summary in their private inbox.</p>
    <label><input type="checkbox" checked={share} onChange={e => setShare(e.target.checked)} /> Share an optional contact email</label>
    {share && <label>Contact email<input type="email" maxLength={254} value={email} onChange={e => setEmail(e.target.value)} /></label>}
    <label><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} /> I agree to send this request to the owner</label>
    <button disabled={busy || !consent || !summary.trim()} type="button" onClick={() => void send()}>Send support request</button>
    <section><h3>Conversation feedback</h3>
      <button type="button" disabled={busy} onClick={() => void outcome('resolved')}>Mark resolved</button>
      <button type="button" disabled={busy} onClick={() => void outcome('unresolved')}>Mark unresolved</button>
    </section>
    {status && <p role="status">{status}</p>}
    {error && <p role="alert">{error}{contact ? ' Contact ' + contact + ' directly.' : ''}</p>}
  </div>
}
