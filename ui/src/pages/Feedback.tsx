import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ClipboardList, Plus } from 'lucide-react';
import { api } from '../api/client';
import { Candidate, FeedbackTemplate, FeedbackTemplateSection, Job, RoundDefinition } from '../api/types';
import { Badge, Button, Card, Empty, ErrorBanner, Field, Input, Modal, Select, Spinner, Textarea } from '../components/ui';

type TemplateDraft = {
  label: string;
  type: FeedbackTemplateSection['type'];
  required: boolean;
  weight: string;
  scale_min: string;
  scale_max: string;
};

const defaultSection = (): TemplateDraft => ({
  label: '',
  type: 'rating',
  required: true,
  weight: '1',
  scale_min: '1',
  scale_max: '5',
});

function CreateTemplateModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const { data: jobs = [] } = useQuery<Job[]>({
    queryKey: ['jobs'],
    queryFn: () => api.get('/jobs'),
    enabled: open,
  });
  const [jobId, setJobId] = useState('');
  const [scope, setScope] = useState<'job' | 'round'>('job');
  const [roundId, setRoundId] = useState('');
  const [name, setName] = useState('');
  const [guidance, setGuidance] = useState('');
  const [sections, setSections] = useState<TemplateDraft[]>([
    defaultSection(),
    { label: 'Recommendation', type: 'recommendation', required: true, weight: '1', scale_min: '1', scale_max: '5' },
  ]);
  const [err, setErr] = useState('');

  const selectedJob = jobs.find((job) => String(job.id) === jobId);
  const rounds = selectedJob?.pipeline_template?.rounds ?? [];

  useEffect(() => {
    if (!jobId && jobs[0]) {
      setJobId(String(jobs[0].id));
    }
  }, [jobs, jobId]);

  useEffect(() => {
    if (rounds.length > 0 && !roundId) {
      setRoundId(String(rounds[0].id));
    }
  }, [roundId, rounds]);

  const addSection = () => setSections((items) => [...items, defaultSection()]);
  const updateSection = (index: number, patch: Partial<TemplateDraft>) => {
    setSections((items) => items.map((item, itemIndex) => (itemIndex === index ? { ...item, ...patch } : item)));
  };
  const removeSection = (index: number) => setSections((items) => items.filter((_, itemIndex) => itemIndex !== index));

  const mut = useMutation({
    mutationFn: () => api.post('/feedback/templates', {
      job_id: jobId ? Number(jobId) : null,
      round_definition_id: scope === 'round' && roundId ? Number(roundId) : null,
      name,
      guidance: guidance || null,
      sections: sections.map((section) => {
        const payload: Record<string, unknown> = {
          label: section.label,
          type: section.type,
          required: section.required,
        };
        if (section.type === 'rating') {
          payload.weight = Number(section.weight || '1');
          payload.scale_min = Number(section.scale_min || '1');
          payload.scale_max = Number(section.scale_max || '5');
        }
        return payload;
      }),
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['feedback-templates'] });
      setErr('');
      setName('');
      setGuidance('');
      setSections([defaultSection()]);
      setScope('job');
      onClose();
    },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <Modal open={open} onClose={onClose} title="Create Feedback Template" width="max-w-3xl">
      <div className="space-y-4">
        {err && <ErrorBanner message={err} />}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Job">
            <Select value={jobId} onChange={(e) => setJobId(e.target.value)}>
              {jobs.map((job) => (
                <option key={job.id} value={job.id}>{job.title}</option>
              ))}
            </Select>
          </Field>
          <Field label="Scope">
            <Select value={scope} onChange={(e) => setScope(e.target.value as 'job' | 'round')}>
              <option value="job">Job-level</option>
              <option value="round" disabled={rounds.length === 0}>Round-level</option>
            </Select>
          </Field>
        </div>

        {scope === 'round' && (
          <Field label="Round">
            <Select value={roundId} onChange={(e) => setRoundId(e.target.value)}>
              {rounds.map((round) => (
                <option key={round.id} value={round.id}>{round.sequence}. {round.name}</option>
              ))}
            </Select>
          </Field>
        )}

        <Field label="Template Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Structured Interview Feedback" />
        </Field>

        <Field label="Guidance">
          <Textarea value={guidance} onChange={(e) => setGuidance(e.target.value)} rows={3} placeholder="Explain what good feedback should capture here." />
        </Field>

        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium text-slate-700">Sections</p>
            <Button size="sm" variant="ghost" onClick={addSection}><Plus className="h-3.5 w-3.5" /> Add Section</Button>
          </div>

          {sections.map((section, index) => (
            <div key={index} className="space-y-3 rounded-xl border border-slate-200 p-4">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Label">
                  <Input value={section.label} onChange={(e) => updateSection(index, { label: e.target.value })} placeholder="Technical Depth" />
                </Field>
                <Field label="Type">
                  <Select value={section.type} onChange={(e) => updateSection(index, { type: e.target.value as TemplateDraft['type'] })}>
                    <option value="rating">Rating</option>
                    <option value="text">Text</option>
                    <option value="recommendation">Recommendation</option>
                    <option value="private_notes">Private Notes</option>
                  </Select>
                </Field>
              </div>

              {section.type === 'rating' && (
                <div className="grid grid-cols-3 gap-3">
                  <Field label="Weight">
                    <Input value={section.weight} onChange={(e) => updateSection(index, { weight: e.target.value })} type="number" min="0.1" step="0.1" />
                  </Field>
                  <Field label="Scale Min">
                    <Input value={section.scale_min} onChange={(e) => updateSection(index, { scale_min: e.target.value })} type="number" min="0" />
                  </Field>
                  <Field label="Scale Max">
                    <Input value={section.scale_max} onChange={(e) => updateSection(index, { scale_max: e.target.value })} type="number" min="1" />
                  </Field>
                </div>
              )}

              <div className="flex items-center justify-between">
                <label className="flex items-center gap-2 text-sm text-slate-600">
                  <input type="checkbox" checked={section.required} onChange={(e) => updateSection(index, { required: e.target.checked })} />
                  Required
                </label>
                <Button size="sm" variant="ghost" onClick={() => removeSection(index)}>Remove</Button>
              </div>
            </div>
          ))}
        </div>

        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={mut.isLoading} onClick={() => mut.mutate()}>Create</Button>
        </div>
      </div>
    </Modal>
  );
}

function ResponseModal({
  template,
  open,
  onClose,
}: {
  template: FeedbackTemplate | null;
  open: boolean;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const { data: candidates = [], isLoading } = useQuery<Candidate[]>({
    queryKey: ['template-candidates', template?.id],
    queryFn: () => api.get(`/candidates${template?.job_id ? `?job_id=${template.job_id}` : ''}`),
    enabled: open && !!template,
  });
  const [candidateId, setCandidateId] = useState('');
  const [sessionId, setSessionId] = useState('');
  const [answers, setAnswers] = useState<Record<string, unknown>>({});
  const [overallScore, setOverallScore] = useState('');
  const [strengths, setStrengths] = useState('');
  const [concerns, setConcerns] = useState('');
  const [recommendation, setRecommendation] = useState('');
  const [err, setErr] = useState('');

  useEffect(() => {
    if (!candidateId && candidates[0]) {
      setCandidateId(String(candidates[0].id));
    }
  }, [candidateId, candidates]);

  const selectedCandidate = candidates.find((candidate) => String(candidate.id) === candidateId);
  const availableSessions = useMemo(() => {
    if (!template?.round_definition_id || !selectedCandidate) return [];
    return selectedCandidate.interview_sessions.filter((session) => session.round_definition_id === template.round_definition_id);
  }, [selectedCandidate, template]);

  useEffect(() => {
    if (template?.round_definition_id) {
      setSessionId(availableSessions[0] ? String(availableSessions[0].id) : '');
    } else {
      setSessionId('');
    }
  }, [availableSessions, template]);

  const setAnswer = (key: string, value: unknown) => setAnswers((current) => ({ ...current, [key]: value }));

  const submitMut = useMutation({
    mutationFn: (status: 'draft' | 'submitted') => api.post('/feedback/responses', {
      template_id: template?.id,
      candidate_id: Number(candidateId),
      interview_session_id: sessionId ? Number(sessionId) : null,
      status,
      overall_score: overallScore ? Number(overallScore) : null,
      strengths: strengths || null,
      concerns: concerns || null,
      recommendation: recommendation || null,
      answers,
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['feedback-templates'] });
      setErr('');
      onClose();
    },
    onError: (e: Error) => setErr(e.message),
  });

  if (!template || !open) return null;

  return (
    <Modal open={open} onClose={onClose} title={`Fill Feedback: ${template.name}`} width="max-w-3xl">
      <div className="space-y-4">
        {err && <ErrorBanner message={err} />}
        {isLoading ? <Spinner /> : (
          <>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Candidate">
                <Select value={candidateId} onChange={(e) => setCandidateId(e.target.value)}>
                  {candidates.map((candidate) => (
                    <option key={candidate.id} value={candidate.id}>{candidate.full_name}</option>
                  ))}
                </Select>
              </Field>
              {template.round_definition_id ? (
                <Field label="Interview Session">
                  <Select value={sessionId} onChange={(e) => setSessionId(e.target.value)}>
                    {availableSessions.map((session) => (
                      <option key={session.id} value={session.id}>Session #{session.id} · {session.status}</option>
                    ))}
                  </Select>
                </Field>
              ) : (
                <Field label="Scope">
                  <Input value="Job-level feedback" disabled />
                </Field>
              )}
            </div>

            {template.guidance && (
              <div className="rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-600">{template.guidance}</div>
            )}

            <div className="space-y-4">
              {template.sections.map((section) => (
                <Field key={section.key} label={`${section.label}${section.required ? ' *' : ''}`}>
                  {section.type === 'rating' ? (
                    <div className="flex flex-wrap gap-2">
                      {Array.from(
                        { length: (section.scale_max ?? 5) - (section.scale_min ?? 1) + 1 },
                        (_, index) => (section.scale_min ?? 1) + index,
                      ).map((value) => (
                        <button
                          key={value}
                          onClick={() => setAnswer(section.key, { score: value })}
                          className={`h-9 w-9 rounded-lg border text-sm font-medium transition-colors ${
                            ((answers[section.key] as { score?: number } | undefined)?.score === value)
                              ? 'border-indigo-600 bg-indigo-600 text-white'
                              : 'border-slate-200 text-slate-600 hover:border-indigo-300'
                          }`}
                        >
                          {value}
                        </button>
                      ))}
                    </div>
                  ) : section.type === 'recommendation' ? (
                    <Select value={recommendation} onChange={(e) => { setRecommendation(e.target.value); setAnswer(section.key, e.target.value); }}>
                      <option value="">Select</option>
                      <option value="strong_yes">Strong Yes</option>
                      <option value="yes">Yes</option>
                      <option value="lean_yes">Lean Yes</option>
                      <option value="lean_no">Lean No</option>
                      <option value="no">No</option>
                    </Select>
                  ) : (
                    <Textarea
                      rows={3}
                      value={String(answers[section.key] ?? '')}
                      onChange={(e) => setAnswer(section.key, e.target.value)}
                    />
                  )}
                </Field>
              ))}
            </div>

            <div className="grid grid-cols-2 gap-3">
              <Field label="Overall Score">
                <Input type="number" min="0" max="100" value={overallScore} onChange={(e) => setOverallScore(e.target.value)} placeholder="Optional if rating sections already cover scoring" />
              </Field>
              <Field label="Recommendation">
                <Input value={recommendation} onChange={(e) => setRecommendation(e.target.value)} placeholder="Optional override" />
              </Field>
            </div>

            <Field label="Strengths">
              <Textarea rows={3} value={strengths} onChange={(e) => setStrengths(e.target.value)} />
            </Field>

            <Field label="Concerns">
              <Textarea rows={3} value={concerns} onChange={(e) => setConcerns(e.target.value)} />
            </Field>

            <div className="flex justify-end gap-2 pt-2">
              <Button variant="ghost" loading={submitMut.isLoading} onClick={() => submitMut.mutate('draft')}>Save Draft</Button>
              <Button variant="primary" loading={submitMut.isLoading} onClick={() => submitMut.mutate('submitted')}>Submit</Button>
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}

function TemplateCard({ template, rounds, onRespond }: {
  template: FeedbackTemplate;
  rounds: RoundDefinition[];
  onRespond: (template: FeedbackTemplate) => void;
}) {
  const round = template.round_definition_id
    ? rounds.find((item) => item.id === template.round_definition_id)
    : undefined;

  return (
    <Card className="p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <ClipboardList className="h-4 w-4 text-slate-400" />
            <p className="text-sm font-semibold text-slate-900">{template.name}</p>
            {round ? <Badge status={round.stage_type} label={round.name} /> : <Badge status="active" label="job-level" />}
          </div>
          <p className="mt-0.5 text-xs text-slate-500">{template.sections.length} sections</p>
        </div>
        <Button size="sm" variant="secondary" onClick={() => onRespond(template)}>Fill Response</Button>
      </div>
    </Card>
  );
}

export default function Feedback() {
  const [showCreate, setShowCreate] = useState(false);
  const [respondTo, setRespondTo] = useState<FeedbackTemplate | null>(null);
  const { data: templates = [], isLoading } = useQuery<FeedbackTemplate[]>({
    queryKey: ['feedback-templates'],
    queryFn: () => api.get('/feedback/templates'),
  });
  const { data: jobs = [] } = useQuery<Job[]>({
    queryKey: ['jobs'],
    queryFn: () => api.get('/jobs'),
  });

  const roundLookup = useMemo(() => {
    const lookup = new Map<number, RoundDefinition>();
    jobs.forEach((job) => {
      job.pipeline_template?.rounds.forEach((round) => lookup.set(round.id, round));
    });
    return lookup;
  }, [jobs]);

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Feedback Templates</h1>
          <p className="mt-0.5 text-sm text-slate-500">{templates.length} templates</p>
        </div>
        <Button variant="primary" onClick={() => setShowCreate(true)}><Plus className="h-4 w-4" />New Template</Button>
      </div>

      {isLoading ? <Spinner /> : templates.length === 0 ? (
        <Empty message="No feedback templates yet." />
      ) : (
        <div className="space-y-2">
          {templates.map((template) => (
            <TemplateCard
              key={template.id}
              template={template}
              rounds={Array.from(roundLookup.values())}
              onRespond={setRespondTo}
            />
          ))}
        </div>
      )}

      <CreateTemplateModal open={showCreate} onClose={() => setShowCreate(false)} />
      <ResponseModal template={respondTo} open={!!respondTo} onClose={() => setRespondTo(null)} />
    </div>
  );
}
