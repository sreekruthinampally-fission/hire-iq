import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Plus, ChevronRight, LayoutGrid, List } from 'lucide-react';
import { api } from '../api/client';
import { Candidate, Job, KanbanBoard } from '../api/types';
import { Button, Badge, Card, Modal, Field, Input, Select, Spinner, Empty, ScorePill, ErrorBanner } from '../components/ui';

function CreateCandidateModal({ open, onClose, jobs }: { open: boolean; onClose: () => void; jobs: Job[] }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({ job_id: '', full_name: '', email: '', phone: '' });
  const [err, setErr] = useState('');
  const mut = useMutation({
    mutationFn: () => api.post('/candidates', { ...form, job_id: Number(form.job_id) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['candidates'] }); onClose(); setErr(''); },
    onError: (e: Error) => setErr(e.message),
  });
  const set = (k: string, v: string) => setForm(f => ({ ...f, [k]: v }));
  return (
    <Modal open={open} onClose={onClose} title="Add Candidate">
      <div className="space-y-4">
        {err && <ErrorBanner message={err} />}
        <Field label="Job *">
          <Select value={form.job_id} onChange={e => set('job_id', e.target.value)}>
            <option value="">Select job…</option>
            {jobs.map(j => <option key={j.id} value={j.id}>{j.title}</option>)}
          </Select>
        </Field>
        <Field label="Full Name *"><Input value={form.full_name} onChange={e => set('full_name', e.target.value)} placeholder="Jane Smith" /></Field>
        <Field label="Email"><Input type="email" value={form.email} onChange={e => set('email', e.target.value)} placeholder="jane@example.com" /></Field>
        <Field label="Phone"><Input value={form.phone} onChange={e => set('phone', e.target.value)} placeholder="+1 555 0100" /></Field>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={mut.isLoading} onClick={() => mut.mutate()}>Add Candidate</Button>
        </div>
      </div>
    </Modal>
  );
}

function KanbanView({ jobs }: { jobs: Job[] }) {
  const [jobId, setJobId] = useState<number | null>(jobs[0]?.id ?? null);
  const navigate = useNavigate();
  const { data: board, isLoading } = useQuery<KanbanBoard>({
    queryKey: ['kanban', jobId],
    queryFn: () => api.get(`/candidates/kanban?job_id=${jobId}`),
    enabled: !!jobId,
  });

  return (
    <div className="space-y-4">
      {jobs.length > 0 && (
        <Select value={jobId ?? ''} onChange={e => setJobId(Number(e.target.value))} className="max-w-xs">
          {jobs.map(j => <option key={j.id} value={j.id}>{j.title}</option>)}
        </Select>
      )}
      {isLoading ? <Spinner /> : !board ? null : (
        <div className="flex gap-3 overflow-x-auto pb-2">
          {board.columns.filter(c => c.count > 0).map(col => (
            <div key={col.stage} className="shrink-0 w-60">
              <div className="flex items-center justify-between mb-2">
                <p className="text-xs font-semibold text-slate-600 uppercase tracking-wide">{col.label}</p>
                <span className="text-xs bg-slate-100 text-slate-500 rounded-full px-2 py-0.5">{col.count}</span>
              </div>
              <div className="space-y-2">
                {col.candidates.map(c => (
                  <Card key={c.candidate_id} className="p-3 cursor-pointer hover:shadow-md transition-shadow" onClick={() => navigate(`/candidates/${c.candidate_id}`)}>
                    <p className="text-sm font-medium text-slate-800">{c.full_name}</p>
                    <p className="text-xs text-slate-500 mt-0.5 truncate">{c.email}</p>
                    {c.current_round_name && (
                      <p className="text-xs text-indigo-600 mt-1">{c.current_round_name}</p>
                    )}
                    {c.total_match_score != null && (
                      <div className="flex items-center gap-1 mt-1.5">
                        <div className="flex-1 bg-slate-100 rounded-full h-1">
                          <div className="bg-indigo-500 h-1 rounded-full" style={{ width: `${Math.min(c.total_match_score, 100)}%` }} />
                        </div>
                        <span className="text-xs text-slate-500">{Math.round(c.total_match_score)}%</span>
                      </div>
                    )}
                  </Card>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function Candidates() {
  const navigate = useNavigate();
  const [view, setView] = useState<'list' | 'kanban'>('list');
  const [showCreate, setShowCreate] = useState(false);
  const [filterJob, setFilterJob] = useState<number | null>(null);

  const { data: jobs = [] } = useQuery<Job[]>({ queryKey: ['jobs'], queryFn: () => api.get('/jobs') });
  const { data: candidates = [], isLoading } = useQuery<Candidate[]>({
    queryKey: ['candidates', filterJob],
    queryFn: () => api.get(`/candidates${filterJob ? `?job_id=${filterJob}` : ''}`),
  });

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Candidates</h1>
          <p className="text-sm text-slate-500 mt-0.5">{candidates.length} total</p>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => setView('list')} className={`p-2 rounded-lg ${view === 'list' ? 'bg-indigo-50 text-indigo-600' : 'text-slate-400 hover:bg-slate-100'}`}><List className="w-4 h-4" /></button>
          <button onClick={() => setView('kanban')} className={`p-2 rounded-lg ${view === 'kanban' ? 'bg-indigo-50 text-indigo-600' : 'text-slate-400 hover:bg-slate-100'}`}><LayoutGrid className="w-4 h-4" /></button>
          <Button variant="primary" onClick={() => setShowCreate(true)}><Plus className="w-4 h-4" />Add Candidate</Button>
        </div>
      </div>

      {view === 'kanban' ? <KanbanView jobs={jobs} /> : (
        <>
          {jobs.length > 0 && (
            <Select value={filterJob ?? ''} onChange={e => setFilterJob(e.target.value ? Number(e.target.value) : null)} className="max-w-xs">
              <option value="">All jobs</option>
              {jobs.map(j => <option key={j.id} value={j.id}>{j.title}</option>)}
            </Select>
          )}
          {isLoading ? <Spinner /> : candidates.length === 0 ? <Empty message="No candidates yet." /> : (
            <div className="space-y-2">
              {candidates.map(c => (
                <Card key={c.id} className="p-4 hover:shadow-md transition-shadow cursor-pointer" onClick={() => navigate(`/candidates/${c.id}`)}>
                  <div className="flex items-center justify-between">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <p className="font-semibold text-sm text-slate-900">{c.full_name}</p>
                        <Badge status={c.status} />
                        {c.is_on_hold && <Badge status="on_hold" label="On Hold" />}
                      </div>
                      <p className="text-xs text-slate-500 mt-0.5">{c.email ?? 'No email'} · {c.skills.slice(0, 3).join(', ')}</p>
                    </div>
                    <div className="flex items-center gap-4 shrink-0">
                      <ScorePill score={c.total_match_score} />
                      <ChevronRight className="w-4 h-4 text-slate-400" />
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </>
      )}
      <CreateCandidateModal open={showCreate} onClose={() => setShowCreate(false)} jobs={jobs} />
    </div>
  );
}
