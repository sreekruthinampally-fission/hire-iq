import { useState, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Upload, Pause, Video } from 'lucide-react';
import { api, uploadFile } from '../api/client';
import { Candidate, PipelineOverview } from '../api/types';
import { Button, Badge, Card, Spinner, ScorePill, SectionHeader, ErrorBanner, Modal, Field } from '../components/ui';

export default function CandidateDetail() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);

  const { data: candidate, isLoading } = useQuery<Candidate>({ queryKey: ['candidate', id], queryFn: () => api.get(`/candidates/${id}`) });
  const { data: pipeline } = useQuery<PipelineOverview>({ queryKey: ['pipeline', id], queryFn: () => api.get(`/candidates/${id}/pipeline`), enabled: !!candidate });

  const uploadMut = useMutation({
    mutationFn: (file: File) => { const fd = new FormData(); fd.append('file', file); return uploadFile(`/candidates/${id}/resume`, fd); },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['candidate', id] }); qc.invalidateQueries({ queryKey: ['pipeline', id] }); },
  });

  const bootstrapMut = useMutation({
    mutationFn: () => api.post(`/candidates/${id}/pipeline/bootstrap`, { generate_questions: true }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['pipeline', id] }); },
  });

  const holdMut = useMutation({
    mutationFn: () => api.post(`/decisions/candidates/${id}/hold`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['candidate', id] }); qc.invalidateQueries({ queryKey: ['pipeline', id] }); },
  });

  const unholdMut = useMutation({
    mutationFn: () => api.post(`/decisions/candidates/${id}/unhold`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['candidate', id] }); qc.invalidateQueries({ queryKey: ['pipeline', id] }); },
  });

  const [showDecision, setShowDecision] = useState(false);
  const [decision, setDecision] = useState({ outcome: 'hire', justification: '' });
  const [decErr, setDecErr] = useState('');
  const decisionMut = useMutation({
    mutationFn: () => api.post(`/decisions/candidates/${id}/final`, decision),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['candidate', id] }); setShowDecision(false); },
    onError: (e: Error) => setDecErr(e.message),
  });

  if (isLoading) return <Spinner />;
  if (!candidate) return <p>Not found</p>;

  const profile = candidate.latest_resume_profile;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex items-center gap-3">
        <button onClick={() => navigate('/candidates')} className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-500"><ArrowLeft className="w-4 h-4" /></button>
        <div className="flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-xl font-bold text-slate-900">{candidate.full_name}</h1>
            <Badge status={candidate.status} />
            {candidate.is_on_hold && <Badge status="on_hold" label="On Hold" />}
            {candidate.applied_via_portal && <Badge status="new" label="Portal" />}
          </div>
          <p className="text-xs text-slate-500 mt-0.5">{candidate.email} {candidate.phone ? `· ${candidate.phone}` : ''}</p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {candidate.is_on_hold
            ? <Button size="sm" variant="secondary" onClick={() => unholdMut.mutate()}>Remove Hold</Button>
            : <Button size="sm" variant="ghost" onClick={() => holdMut.mutate()}><Pause className="w-3.5 h-3.5" />Hold</Button>
          }
          <Button size="sm" variant="primary" onClick={() => { setDecErr(''); setShowDecision(true); }}>Record Decision</Button>
        </div>
      </div>

      <div className="grid md:grid-cols-3 gap-5">
        {/* Resume / Profile */}
        <Card className="p-5 md:col-span-1">
          <SectionHeader title="Resume" action={
            <button className="text-indigo-600 hover:text-indigo-700" onClick={() => fileRef.current?.click()}>
              <Upload className="w-4 h-4" />
            </button>
          } />
          <input ref={fileRef} type="file" accept=".pdf,.docx,.txt" className="hidden"
            onChange={e => { if (e.target.files?.[0]) uploadMut.mutate(e.target.files[0]); }} />
          {uploadMut.isLoading && <p className="text-xs text-indigo-600">Uploading & parsing…</p>}
          {profile ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <ScorePill score={candidate.total_match_score} />
                <Badge status={profile.parse_status} />
              </div>
              {profile.headline && <p className="text-sm text-slate-700">{profile.headline}</p>}
              <div>
                <p className="text-xs text-slate-500 mb-1">Skills</p>
                <div className="flex flex-wrap gap-1">
                  {profile.skills.slice(0, 8).map(s => (
                    <span key={s} className="bg-slate-100 text-slate-700 text-xs px-2 py-0.5 rounded-full">{s}</span>
                  ))}
                </div>
              </div>
              {profile.recent_titles.length > 0 && (
                <div>
                  <p className="text-xs text-slate-500 mb-1">Recent Titles</p>
                  <p className="text-sm text-slate-700">{profile.recent_titles.slice(0, 2).join(', ')}</p>
                </div>
              )}
              {profile.years_of_experience != null && (
                <p className="text-xs text-slate-500">{profile.years_of_experience} yrs experience</p>
              )}
              {profile.warnings.length > 0 && (
                <p className="text-xs text-amber-600">{profile.warnings[0]}</p>
              )}
            </div>
          ) : (
            <p className="text-sm text-slate-400">No resume uploaded yet.</p>
          )}
        </Card>

        {/* Pipeline */}
        <Card className="p-5 md:col-span-2">
          <SectionHeader title="Interview Pipeline" action={
            !pipeline?.rounds?.length
              ? <Button size="sm" variant="secondary" loading={bootstrapMut.isLoading} onClick={() => bootstrapMut.mutate()}>Bootstrap Pipeline</Button>
              : null
          } />
          {!pipeline ? (
            <p className="text-sm text-slate-400">No pipeline yet.</p>
          ) : (
            <div className="space-y-2">
              {pipeline.rounds.map(round => (
                <div key={round.round_definition_id} className="flex items-center gap-3 bg-slate-50 rounded-lg px-4 py-3">
                  <span className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-semibold shrink-0 ${
                    round.status === 'completed' ? 'bg-emerald-500 text-white' :
                    round.status === 'in_progress' ? 'bg-indigo-500 text-white' :
                    'bg-slate-200 text-slate-600'
                  }`}>{round.sequence}</span>
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-slate-800">{round.name}</p>
                    <p className="text-xs text-slate-500">{round.stage_type}</p>
                  </div>
                  <Badge status={round.status} />
                  {round.score != null && <ScorePill score={round.score} />}
                  {round.session_id && (
                    <Button size="sm" variant="ghost" onClick={() => navigate(`/interview/${round.session_id}`)}>
                      <Video className="w-3.5 h-3.5" />
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* Decision modal */}
      <Modal open={showDecision} onClose={() => setShowDecision(false)} title="Record Final Decision">
        <div className="space-y-4">
          {decErr && <ErrorBanner message={decErr} />}
          <Field label="Outcome">
            <select className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm" value={decision.outcome} onChange={e => setDecision(d => ({ ...d, outcome: e.target.value }))}>
              <option value="hire">Hire</option>
              <option value="no_hire">No Hire</option>
              <option value="hold">Hold</option>
            </select>
          </Field>
          <Field label="Justification" hint="Minimum 50 characters">
            <textarea className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm resize-none" rows={4}
              value={decision.justification} onChange={e => setDecision(d => ({ ...d, justification: e.target.value }))}
              placeholder="Provide a clear rationale for this decision..." />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={() => setShowDecision(false)}>Cancel</Button>
            <Button variant="primary" loading={decisionMut.isLoading} onClick={() => decisionMut.mutate()}>Record</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
