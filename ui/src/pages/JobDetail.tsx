import { useMemo, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, ClipboardList, Eye, EyeOff, GitBranch, Plus, Sparkles, Zap } from 'lucide-react';
import { api } from '../api/client';
import { FeedbackTemplate, FeedbackTemplateSection, JDVersion, Job, RoundDefinition } from '../api/types';
import { Button, Badge, Card, Modal, Field, Input, Select, Spinner, SectionHeader, ErrorBanner, Textarea } from '../components/ui';

function PipelineSection({ job }: { job: Job }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [rf, setRf] = useState('generic');
  const mut = useMutation({
    mutationFn: () => api.post(`/jobs/${job.id}/pipeline-template/default`, { role_family: rf, overwrite: false }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['job', job.id] });
      setOpen(false);
    },
  });

  if (job.pipeline_template) {
    return (
      <div className="space-y-2">
        <p className="text-sm font-medium text-slate-700">{job.pipeline_template.name}</p>
        <div className="space-y-1.5">
          {job.pipeline_template.rounds.map((r) => (
            <div key={r.id} className="flex items-center gap-3 rounded-lg bg-slate-50 px-3 py-2">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-600 text-xs font-medium text-white">{r.sequence}</span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-slate-800">{r.name}</p>
                <p className="text-xs text-slate-500">{r.stage_type} · {r.duration_minutes}min</p>
              </div>
              <Badge status={r.stage_type} />
            </div>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div>
      <p className="mb-3 text-sm text-slate-500">No pipeline attached yet.</p>
      <Button variant="secondary" size="sm" onClick={() => setOpen(true)}><GitBranch className="h-4 w-4" />Attach Default Pipeline</Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Attach Pipeline">
        <div className="space-y-4">
          <Field label="Role Family">
            <Select value={rf} onChange={(e) => setRf(e.target.value)}>
              <option value="generic">Generic</option>
              <option value="python">Python</option>
              <option value="architect">Architect</option>
            </Select>
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" loading={mut.isLoading} onClick={() => mut.mutate()}>Attach</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

function JDVersionCard({ v, onPublish, publishLoading }: {
  v: JDVersion;
  onPublish: (id: number) => void;
  publishLoading: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-slate-500">v{v.version_number}</span>
            <Badge status={v.status} />
            {String(v.source).startsWith('ai') && (
              <span className="flex items-center gap-1 rounded-full bg-indigo-50 px-1.5 py-0.5 text-xs text-indigo-600">
                <Sparkles className="h-3 w-3" /> AI
              </span>
            )}
          </div>
          <p className="mt-1 line-clamp-2 text-sm text-slate-700">{v.summary ?? v.full_text.slice(0, 120)}</p>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <button onClick={() => setExpanded((e) => !e)} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100">
            {expanded ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
          </button>
          {v.status === 'approved' && (
            <Button size="sm" variant="primary" loading={publishLoading} onClick={() => onPublish(v.id)}>Publish</Button>
          )}
        </div>
      </div>
      {expanded && (
        <pre className="mt-3 overflow-x-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-xs leading-relaxed text-slate-600">
          {v.full_text}
        </pre>
      )}
    </Card>
  );
}

function JDVersionsSection({ job }: { job: Job }) {
  const qc = useQueryClient();
  const { data: versions = [] } = useQuery<JDVersion[]>({
    queryKey: ['jd-versions', job.id],
    queryFn: () => api.get(`/jobs/${job.id}/jd-versions`),
  });

  const [showAI, setShowAI] = useState(false);
  const [aiForm, setAiForm] = useState({
    skills: '',
    experience_level: '',
    tone: 'professional',
    extra_context: '',
  });
  const [aiErr, setAiErr] = useState('');

  const aiMut = useMutation({
    mutationFn: () => api.post(`/jobs/${job.id}/jd-versions/generate-ai`, {
      required_skills: aiForm.skills.split(',').map((s) => s.trim()).filter(Boolean),
      experience_level: aiForm.experience_level || null,
      tone: aiForm.tone,
      extra_context: aiForm.extra_context || null,
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['jd-versions', job.id] });
      setShowAI(false);
      setAiErr('');
    },
    onError: (e: Error) => setAiErr(e.message),
  });

  const publishMut = useMutation({
    mutationFn: (id: number) => api.post(`/jobs/${job.id}/jd-versions/${id}/publish`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['jd-versions', job.id] });
      qc.invalidateQueries({ queryKey: ['job', job.id] });
    },
  });

  const extractMut = useMutation({
    mutationFn: () => api.post(`/jobs/${job.id}/keywords/extract`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['job', job.id] }),
  });

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="primary" onClick={() => setShowAI(true)}>
          <Sparkles className="h-3.5 w-3.5" /> Generate with AI
        </Button>
        <Button size="sm" variant="ghost" loading={extractMut.isLoading} onClick={() => extractMut.mutate()}>
          <Zap className="h-3.5 w-3.5" /> Extract Keywords
        </Button>
      </div>

      {versions.length === 0 && (
        <p className="text-sm text-slate-400">No JD versions yet. Click "Generate with AI" to create one.</p>
      )}

      {versions.map((v) => (
        <JDVersionCard
          key={v.id}
          v={v}
          onPublish={(id) => publishMut.mutate(id)}
          publishLoading={publishMut.isLoading}
        />
      ))}

      <Modal open={showAI} onClose={() => setShowAI(false)} title="Generate JD with AI">
        <div className="space-y-4">
          {aiErr && <ErrorBanner message={aiErr} />}

          <div className="flex items-start gap-2 rounded-lg bg-indigo-50 px-3 py-2 text-xs text-indigo-700">
            <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>The configured model will draft a full job description from your inputs.</span>
          </div>

          <Field label="Skills Required" hint="Comma-separated; leave blank to use extracted keywords">
            <Input
              value={aiForm.skills}
              onChange={(e) => setAiForm((f) => ({ ...f, skills: e.target.value }))}
              placeholder="Python, FastAPI, PostgreSQL, AWS"
            />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Experience Level">
              <Select value={aiForm.experience_level} onChange={(e) => setAiForm((f) => ({ ...f, experience_level: e.target.value }))}>
                <option value="">Not specified</option>
                <option value="Junior (0-2 years)">Junior (0-2 yrs)</option>
                <option value="Mid-level (3-5 years)">Mid-level (3-5 yrs)</option>
                <option value="Senior (5-8 years)">Senior (5-8 yrs)</option>
                <option value="Staff / Principal (8+ years)">Staff / Principal</option>
              </Select>
            </Field>
            <Field label="Tone">
              <Select value={aiForm.tone} onChange={(e) => setAiForm((f) => ({ ...f, tone: e.target.value }))}>
                <option value="professional">Professional</option>
                <option value="friendly and approachable">Friendly</option>
                <option value="concise and direct">Concise</option>
                <option value="startup and energetic">Startup</option>
              </Select>
            </Field>
          </div>

          <Field label="Extra Context">
            <Textarea
              rows={3}
              value={aiForm.extra_context}
              onChange={(e) => setAiForm((f) => ({ ...f, extra_context: e.target.value }))}
              placeholder="Team size, mission, domain context, must-have ownership, and so on."
            />
          </Field>

          <div className="flex justify-end gap-2 pt-1">
            <Button variant="ghost" onClick={() => setShowAI(false)}>Cancel</Button>
            <Button variant="primary" loading={aiMut.isLoading} onClick={() => aiMut.mutate()}>
              <Sparkles className="h-3.5 w-3.5" />
              {aiMut.isLoading ? 'Generating...' : 'Generate JD'}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}

type TemplateDraft = {
  label: string;
  type: FeedbackTemplateSection['type'];
  required: boolean;
  weight: string;
  scale_min: string;
  scale_max: string;
};

const defaultTemplateSection = (): TemplateDraft => ({
  label: '',
  type: 'rating',
  required: true,
  weight: '1',
  scale_min: '1',
  scale_max: '5',
});

function FeedbackTemplateModal({
  job,
  open,
  onClose,
}: {
  job: Job;
  open: boolean;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const rounds = job.pipeline_template?.rounds ?? [];
  const [scope, setScope] = useState<'job' | 'round'>('job');
  const [roundId, setRoundId] = useState<string>(rounds[0]?.id ? String(rounds[0].id) : '');
  const [name, setName] = useState('');
  const [guidance, setGuidance] = useState('');
  const [sections, setSections] = useState<TemplateDraft[]>([
    defaultTemplateSection(),
    { label: 'Recommendation', type: 'recommendation', required: true, weight: '1', scale_min: '1', scale_max: '5' },
  ]);
  const [err, setErr] = useState('');

  const addSection = () => setSections((items) => [...items, defaultTemplateSection()]);
  const updateSection = (index: number, patch: Partial<TemplateDraft>) => {
    setSections((items) => items.map((item, itemIndex) => (itemIndex === index ? { ...item, ...patch } : item)));
  };
  const removeSection = (index: number) => {
    setSections((items) => items.filter((_, itemIndex) => itemIndex !== index));
  };

  const mut = useMutation({
    mutationFn: () => api.post('/feedback/templates', {
      job_id: job.id,
      round_definition_id: scope === 'round' && roundId ? Number(roundId) : null,
      name,
      guidance: guidance || null,
      sections: sections.map((section) => {
        const base = {
          label: section.label,
          type: section.type,
          required: section.required,
        } as Record<string, unknown>;
        if (section.type === 'rating') {
          base.weight = Number(section.weight || '1');
          base.scale_min = Number(section.scale_min || '1');
          base.scale_max = Number(section.scale_max || '5');
        }
        return base;
      }),
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['feedback-templates', job.id] });
      qc.invalidateQueries({ queryKey: ['job', job.id] });
      setErr('');
      setName('');
      setGuidance('');
      setSections([defaultTemplateSection()]);
      setScope('job');
      setRoundId(rounds[0]?.id ? String(rounds[0].id) : '');
      onClose();
    },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <Modal open={open} onClose={onClose} title="Attach Feedback Template" width="max-w-3xl">
      <div className="space-y-4">
        {err && <ErrorBanner message={err} />}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Template Name">
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Structured Technical Feedback" />
          </Field>
          <Field label="Scope">
            <Select value={scope} onChange={(e) => setScope(e.target.value as 'job' | 'round')}>
              <option value="job">Job-level</option>
              <option value="round" disabled={rounds.length === 0}>Round-level</option>
            </Select>
          </Field>
        </div>

        {scope === 'round' && rounds.length > 0 && (
          <Field label="Round">
            <Select value={roundId} onChange={(e) => setRoundId(e.target.value)}>
              {rounds.map((round) => (
                <option key={round.id} value={round.id}>{round.sequence}. {round.name}</option>
              ))}
            </Select>
          </Field>
        )}

        <Field label="Guidance">
          <Textarea
            rows={3}
            value={guidance}
            onChange={(e) => setGuidance(e.target.value)}
            placeholder="What should reviewers pay attention to in this form?"
          />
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
          <Button variant="primary" loading={mut.isLoading} onClick={() => mut.mutate()}>Attach Template</Button>
        </div>
      </div>
    </Modal>
  );
}

function TemplateChip({ template }: { template: FeedbackTemplate }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
      <p className="text-sm font-medium text-slate-800">{template.name}</p>
      <p className="mt-0.5 text-xs text-slate-500">{template.sections.length} sections</p>
    </div>
  );
}

function roundNameMap(rounds: RoundDefinition[]) {
  const map = new Map<number, RoundDefinition>();
  rounds.forEach((round) => map.set(round.id, round));
  return map;
}

function FeedbackSection({ job }: { job: Job }) {
  const [open, setOpen] = useState(false);
  const rounds = job.pipeline_template?.rounds ?? [];
  const roundLookup = useMemo(() => roundNameMap(rounds), [rounds]);
  const { data: templates = [], isLoading } = useQuery<FeedbackTemplate[]>({
    queryKey: ['feedback-templates', job.id],
    queryFn: () => api.get(`/feedback/templates?job_id=${job.id}`),
  });

  const jobTemplates = templates.filter((template) => !template.round_definition_id);
  const roundTemplates = templates.filter((template) => template.round_definition_id);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="primary" onClick={() => setOpen(true)}>
          <ClipboardList className="h-3.5 w-3.5" /> Attach Feedback Form
        </Button>
      </div>

      {isLoading ? <Spinner /> : (
        <div className="space-y-4">
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Job-Level</p>
            {jobTemplates.length === 0 ? (
              <p className="text-sm text-slate-400">No job-level feedback template attached.</p>
            ) : (
              <div className="space-y-2">
                {jobTemplates.map((template) => <TemplateChip key={template.id} template={template} />)}
              </div>
            )}
          </div>

          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Round-Level</p>
            {roundTemplates.length === 0 ? (
              <p className="text-sm text-slate-400">No round-specific feedback templates attached.</p>
            ) : (
              <div className="space-y-2">
                {roundTemplates.map((template) => {
                  const round = template.round_definition_id ? roundLookup.get(template.round_definition_id) : undefined;
                  return (
                    <div key={template.id} className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-medium text-slate-800">{template.name}</p>
                        {round && <Badge status={round.stage_type} label={round.name} />}
                      </div>
                      <p className="mt-0.5 text-xs text-slate-500">{template.sections.length} sections</p>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      <FeedbackTemplateModal job={job} open={open} onClose={() => setOpen(false)} />
    </div>
  );
}

export default function JobDetail() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { data: job, isLoading } = useQuery<Job>({
    queryKey: ['job', Number(id)],
    queryFn: () => api.get(`/jobs/${id}`),
  });
  const [statusEdit, setStatusEdit] = useState(false);
  const [newStatus, setNewStatus] = useState('');
  const statusMut = useMutation({
    mutationFn: () => api.patch(`/jobs/${id}`, { status: newStatus }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['job', Number(id)] });
      setStatusEdit(false);
    },
  });
  const saveTemplateMut = useMutation({
    mutationFn: (name: string) => api.post(`/jobs/${id}/save-as-template`, { name }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['job', Number(id)] });
    },
  });

  if (isLoading) return <Spinner />;
  if (!job) return <p>Not found</p>;

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3">
        <button onClick={() => navigate('/jobs')} className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><ArrowLeft className="h-4 w-4" /></button>
        <div className="flex-1">
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900">{job.title}</h1>
            <Badge status={job.status} />
          </div>
          <p className="text-xs text-slate-500">{[job.department, job.location].filter(Boolean).join(' · ')}</p>
        </div>
        <div className="flex gap-2">
          <Button size="sm" variant="ghost" onClick={() => saveTemplateMut.mutate(`${job.title} Template`)}>Save as Template</Button>
          <Button size="sm" variant="secondary" onClick={() => { setNewStatus(job.status); setStatusEdit(true); }}>Change Status</Button>
        </div>
      </div>

      {job.keywords.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {job.keywords.map((keyword) => (
            <span key={keyword.id} className="rounded-full bg-indigo-50 px-2 py-0.5 text-xs text-indigo-700">{keyword.keyword}</span>
          ))}
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-3">
        <Card className="p-5 xl:col-span-2">
          <SectionHeader title="JD Versions" action={null} />
          <JDVersionsSection job={job} />
        </Card>
        <Card className="p-5">
          <SectionHeader title="Pipeline" />
          <PipelineSection job={job} />
        </Card>
      </div>

      <Card className="p-5">
        <SectionHeader title="Feedback Forms" />
        <FeedbackSection job={job} />
      </Card>

      <Modal open={statusEdit} onClose={() => setStatusEdit(false)} title="Change Job Status">
        <div className="space-y-4">
          <Field label="Status">
            <Select value={newStatus} onChange={(e) => setNewStatus(e.target.value)}>
              {['draft', 'active', 'paused', 'on_hold', 'closed'].map((status) => (
                <option key={status} value={status}>{status.replace('_', ' ')}</option>
              ))}
            </Select>
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setStatusEdit(false)}>Cancel</Button>
            <Button variant="primary" loading={statusMut.isLoading} onClick={() => statusMut.mutate()}>Update</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
