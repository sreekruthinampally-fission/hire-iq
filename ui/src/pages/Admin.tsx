import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Users, Settings, ShieldCheck, BarChart3, Trash2, Plus, AlertTriangle } from 'lucide-react';
import { api } from '../api/client';
import { AnalyticsSummary } from '../api/types';
import { Button, Badge, Card, Modal, Field, Input, Select, Spinner, SectionHeader, ErrorBanner, StatCard } from '../components/ui';

type User = { id: number; name: string; email: string; role: string; is_active: boolean };
type OrgSettings = { org_name: string; feedback_sla_days: number; blind_feedback_default: boolean };
type AuditEntry = { id: number; action: string; actor_email: string; target_type: string; created_at: string; details: any };

function UsersTab() {
  const qc = useQueryClient();
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState({ name: '', email: '', role: 'TA' });
  const [err, setErr] = useState('');

  const { data: users = [], isLoading } = useQuery<User[]>({
    queryKey: ['admin-users'],
    queryFn: () => api.get('/admin/users'),
  });

  const addMut = useMutation({
    mutationFn: () => api.post('/admin/users', form),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['admin-users'] }); setShowAdd(false); setErr(''); },
    onError: (e: Error) => setErr(e.message),
  });

  const deactivateMut = useMutation({
    mutationFn: (id: number) => api.post(`/admin/users/${id}/deactivate`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-users'] }),
  });

  if (isLoading) return <Spinner />;

  return (
    <div className="space-y-4">
      <SectionHeader title="Users" action={
        <Button size="sm" variant="primary" onClick={() => setShowAdd(true)}><Plus className="w-3.5 h-3.5" /> Add User</Button>
      } />
      <div className="space-y-2">
        {users.map(u => (
          <Card key={u.id} className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <div className="flex items-center gap-2">
                  <p className="font-medium text-sm text-slate-900">{u.name}</p>
                  <Badge status={u.role.toLowerCase()} label={u.role} />
                  {!u.is_active && <Badge status="closed" label="Inactive" />}
                </div>
                <p className="text-xs text-slate-500 mt-0.5">{u.email}</p>
              </div>
              {u.is_active && (
                <Button size="sm" variant="ghost" onClick={() => deactivateMut.mutate(u.id)}>
                  Deactivate
                </Button>
              )}
            </div>
          </Card>
        ))}
      </div>

      <Modal open={showAdd} onClose={() => setShowAdd(false)} title="Add User">
        <div className="space-y-4">
          {err && <ErrorBanner message={err} />}
          <Field label="Name *"><Input value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} placeholder="Jane Smith" /></Field>
          <Field label="Email *"><Input type="email" value={form.email} onChange={e => setForm(f => ({ ...f, email: e.target.value }))} placeholder="jane@company.com" /></Field>
          <Field label="Role">
            <Select value={form.role} onChange={e => setForm(f => ({ ...f, role: e.target.value }))}>
              {['ADMIN', 'TA', 'INTERVIEWER', 'HIRING_MANAGER'].map(r => <option key={r} value={r}>{r}</option>)}
            </Select>
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setShowAdd(false)}>Cancel</Button>
            <Button variant="primary" loading={addMut.isLoading} onClick={() => addMut.mutate()}>Add</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

function OrgSettingsTab() {
  const qc = useQueryClient();
  const { data: settings, isLoading } = useQuery<OrgSettings>({
    queryKey: ['org-settings'],
    queryFn: () => api.get('/admin/settings'),
  });

  const [form, setForm] = useState<OrgSettings | null>(null);
  const [saved, setSaved] = useState(false);

  const mut = useMutation({
    mutationFn: () => api.patch('/admin/settings', form),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['org-settings'] }); setSaved(true); setTimeout(() => setSaved(false), 2000); },
  });

  if (isLoading) return <Spinner />;

  const current = form ?? settings ?? { org_name: '', feedback_sla_days: 3, blind_feedback_default: false };

  return (
    <div className="space-y-4">
      <SectionHeader title="Organisation Settings" />
      <Card className="p-5 space-y-4">
        <Field label="Organisation Name">
          <Input value={current.org_name} onChange={e => setForm(f => ({ ...(f ?? current), org_name: e.target.value }))} />
        </Field>
        <Field label="Feedback SLA (days)">
          <Input type="number" min="1" value={current.feedback_sla_days}
            onChange={e => setForm(f => ({ ...(f ?? current), feedback_sla_days: Number(e.target.value) }))} />
        </Field>
        <Field label="Blind Feedback by Default">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setForm(f => ({ ...(f ?? current), blind_feedback_default: !current.blind_feedback_default }))}
              className={`relative w-11 h-6 rounded-full transition-colors ${current.blind_feedback_default ? 'bg-indigo-600' : 'bg-slate-200'}`}
            >
              <span className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-white shadow transition-transform ${current.blind_feedback_default ? 'translate-x-5' : ''}`} />
            </button>
            <span className="text-sm text-slate-600">{current.blind_feedback_default ? 'Enabled' : 'Disabled'}</span>
          </div>
        </Field>
        <div className="flex items-center gap-3">
          <Button variant="primary" loading={mut.isLoading} onClick={() => mut.mutate()}>Save</Button>
          {saved && <span className="text-sm text-emerald-600">Saved!</span>}
        </div>
      </Card>
    </div>
  );
}

function AnalyticsTab() {
  const { data: analytics, isLoading } = useQuery<AnalyticsSummary>({
    queryKey: ['analytics'],
    queryFn: () => api.get('/admin/analytics'),
  });

  if (isLoading) return <Spinner />;
  if (!analytics) return <p className="text-sm text-slate-400">No data available.</p>;

  return (
    <div className="space-y-5">
      <SectionHeader title="Analytics" />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatCard label="Total Jobs" value={analytics.total_jobs ?? 0} icon={<BarChart3 className="w-5 h-5" />} />
        <StatCard label="Candidates" value={analytics.total_candidates ?? 0} icon={<Users className="w-5 h-5" />} />
        <StatCard label="Sessions" value={analytics.total_sessions ?? 0} icon={<BarChart3 className="w-5 h-5" />} />
        <StatCard
          label="Avg Match Score"
          value={analytics.avg_match_score ? `${Math.round(analytics.avg_match_score)}%` : '—'}
          icon={<BarChart3 className="w-5 h-5" />}
        />
      </div>

      <div className="grid md:grid-cols-3 gap-4">
        <Card className="p-4 text-center">
          <p className="text-2xl font-bold text-emerald-600">{analytics.hired_count ?? 0}</p>
          <p className="text-xs text-slate-500 mt-1">Hired</p>
        </Card>
        <Card className="p-4 text-center">
          <p className="text-2xl font-bold text-red-500">{analytics.rejected_count ?? 0}</p>
          <p className="text-xs text-slate-500 mt-1">Rejected</p>
        </Card>
        <Card className="p-4 text-center">
          <p className="text-2xl font-bold text-amber-500">{analytics.on_hold_count ?? 0}</p>
          <p className="text-xs text-slate-500 mt-1">On Hold</p>
        </Card>
      </div>

      {(analytics.per_round_pass_rates?.length ?? 0) > 0 && (
        <Card className="p-5">
          <SectionHeader title="Round Pass Rates" />
          <div className="space-y-2 mt-3">
            {analytics.per_round_pass_rates.map((r: any) => (
              <div key={r.round_name ?? r.round} className="flex items-center gap-3">
                <p className="text-sm text-slate-700 w-40 truncate">{r.round_name ?? r.round}</p>
                <div className="flex-1 bg-slate-100 rounded-full h-2">
                  <div className="bg-indigo-500 h-2 rounded-full" style={{ width: `${Math.round((r.pass_rate ?? 0) * 100)}%` }} />
                </div>
                <span className="text-xs text-slate-500 w-10 text-right">{r.pass_rate != null ? `${Math.round(r.pass_rate * 100)}%` : '—'}</span>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

function AuditLogTab() {
  const { data: logs = [], isLoading } = useQuery<AuditEntry[]>({
    queryKey: ['audit-log'],
    queryFn: () => api.get('/admin/audit-log'),
  });

  if (isLoading) return <Spinner />;

  return (
    <div className="space-y-4">
      <SectionHeader title="Audit Log" />
      <div className="space-y-2">
        {logs.length === 0 ? (
          <p className="text-sm text-slate-400">No audit entries yet.</p>
        ) : (
          logs.map(entry => (
            <Card key={entry.id} className="p-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs bg-slate-100 text-slate-700 px-2 py-0.5 rounded font-mono">{entry.action}</span>
                    <span className="text-xs text-slate-500">{entry.target_type}</span>
                  </div>
                  <p className="text-xs text-slate-600 mt-0.5">{entry.actor_email}</p>
                </div>
                <p className="text-xs text-slate-400 shrink-0">{new Date(entry.created_at).toLocaleDateString()}</p>
              </div>
            </Card>
          ))
        )}
      </div>
    </div>
  );
}

function GDPRTab() {
  const [candidateId, setCandidateId] = useState('');
  const [showConfirm, setShowConfirm] = useState(false);
  const [result, setResult] = useState('');

  const purgeMut = useMutation({
    mutationFn: () => api.post(`/admin/gdpr/purge/${candidateId}`, {}),
    onSuccess: () => { setResult('Candidate PII purged successfully.'); setShowConfirm(false); },
    onError: (e: Error) => setResult(`Error: ${e.message}`),
  });

  const exportMut = useMutation({
    mutationFn: () => api.get(`/admin/gdpr/export/${candidateId}`),
    onSuccess: (data: any) => {
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `candidate_${candidateId}_export.json`;
      a.click();
    },
  });

  return (
    <div className="space-y-4">
      <SectionHeader title="GDPR Tools" />
      <Card className="p-5 space-y-4">
        <div className="flex items-center gap-2 text-amber-600 bg-amber-50 rounded-lg p-3">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <p className="text-xs">Purge is irreversible. All candidate PII will be nullified.</p>
        </div>
        <Field label="Candidate ID">
          <Input type="number" value={candidateId} onChange={e => setCandidateId(e.target.value)} placeholder="Enter candidate ID…" />
        </Field>
        <div className="flex gap-2">
          <Button variant="secondary" loading={exportMut.isLoading} onClick={() => exportMut.mutate()}>Export Data</Button>
          <Button variant="danger" onClick={() => setShowConfirm(true)} disabled={!candidateId}>Purge PII</Button>
        </div>
        {result && <p className={`text-sm ${result.startsWith('Error') ? 'text-red-500' : 'text-emerald-600'}`}>{result}</p>}
      </Card>

      <Modal open={showConfirm} onClose={() => setShowConfirm(false)} title="Confirm GDPR Purge">
        <div className="space-y-4">
          <p className="text-sm text-slate-700">This will permanently erase all PII for candidate <strong>#{candidateId}</strong>. This action cannot be undone.</p>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setShowConfirm(false)}>Cancel</Button>
            <Button variant="danger" loading={purgeMut.isLoading} onClick={() => purgeMut.mutate()}>Confirm Purge</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

const TABS = [
  { id: 'users', label: 'Users', icon: Users },
  { id: 'settings', label: 'Settings', icon: Settings },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
  { id: 'audit', label: 'Audit Log', icon: ShieldCheck },
  { id: 'gdpr', label: 'GDPR', icon: Trash2 },
];

export default function Admin() {
  const [tab, setTab] = useState('users');

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Admin Panel</h1>
        <p className="text-sm text-slate-500 mt-0.5">System configuration and management</p>
      </div>

      <div className="flex gap-1 border-b border-slate-200">
        {TABS.map(t => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`flex items-center gap-1.5 px-4 py-2.5 text-sm font-medium border-b-2 transition-colors ${
              tab === t.id
                ? 'border-indigo-600 text-indigo-600'
                : 'border-transparent text-slate-500 hover:text-slate-700'
            }`}
          >
            <t.icon className="w-4 h-4" />
            {t.label}
          </button>
        ))}
      </div>

      <div>
        {tab === 'users' && <UsersTab />}
        {tab === 'settings' && <OrgSettingsTab />}
        {tab === 'analytics' && <AnalyticsTab />}
        {tab === 'audit' && <AuditLogTab />}
        {tab === 'gdpr' && <GDPRTab />}
      </div>
    </div>
  );
}
