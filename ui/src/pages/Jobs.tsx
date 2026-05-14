import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Plus, ChevronRight, Sparkles } from 'lucide-react';
import { api } from '../api/client';
import { Job } from '../api/types';
import { Button, Badge, Card, Modal, Field, Input, Select, Textarea, Spinner, Empty, ErrorBanner } from '../components/ui';

function CreateJobModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({
    title: '',
    department: '',
    location: '',
    experience_level: '',
    status: 'draft',
    description: '',
    domain_tags: '',
  });
  const [err, setErr] = useState('');
  const [aiGeneratedJd, setAiGeneratedJd] = useState(false);

  const resetForm = () => {
    setForm({
      title: '',
      department: '',
      location: '',
      experience_level: '',
      status: 'draft',
      description: '',
      domain_tags: '',
    });
    setErr('');
    setAiGeneratedJd(false);
  };

  const mut = useMutation({
    mutationFn: () => api.post<Job>('/jobs', {
      ...form,
      domain_tags: form.domain_tags ? form.domain_tags.split(',').map(s => s.trim()).filter(Boolean) : [],
      jd_text: aiGeneratedJd ? form.description : null,
    }),
    onSuccess: (createdJob) => {
      qc.setQueryData<Job[]>(['jobs'], (current = []) => {
        const withoutDuplicate = current.filter(job => job.id !== createdJob.id);
        return [createdJob, ...withoutDuplicate];
      });
      qc.invalidateQueries({ queryKey: ['jobs'] });
      resetForm();
      onClose();
    },
    onError: (e: Error) => setErr(e.message),
  });

  const jdAssistMut = useMutation({
    mutationFn: () => api.post<{ full_text: string; summary?: string; skills: string[]; source: string }>('/jobs/assist/jd-draft', {
      title: form.title.trim(),
      department: form.department.trim() || null,
      location: form.location.trim() || null,
      experience_level: form.experience_level.trim() || null,
      required_skills: form.domain_tags ? form.domain_tags.split(',').map(s => s.trim()).filter(Boolean) : [],
      tone: 'professional',
      extra_context: form.description.trim() || null,
    }),
    onSuccess: (data) => {
      setForm(f => ({ ...f, description: data.full_text }));
      setAiGeneratedJd(true);
      setErr('');
    },
    onError: (e: Error) => setErr(e.message),
  });

  const set = (k: string, v: string) => setForm(f => ({ ...f, [k]: v }));

  return (
    <Modal open={open} onClose={() => { resetForm(); onClose(); }} title="Create Job">
      <div className="space-y-4">
        {err && <ErrorBanner message={err} />}
        <Field label="Job Title *">
          <Input value={form.title} onChange={e => set('title', e.target.value)} placeholder="e.g. Senior Python Developer" />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Department">
            <Input value={form.department} onChange={e => set('department', e.target.value)} placeholder="Engineering" />
          </Field>
          <Field label="Location">
            <Input value={form.location} onChange={e => set('location', e.target.value)} placeholder="Remote" />
          </Field>
        </div>
        <Field label="Experience required">
          <Input
            value={form.experience_level}
            onChange={e => set('experience_level', e.target.value)}
            placeholder="e.g. 3-5 years"
          />
        </Field>
        <Field label="Status">
          <Select value={form.status} onChange={e => set('status', e.target.value)}>
            <option value="draft">Draft</option>
            <option value="active">Active</option>
          </Select>
          <p className="mt-1 text-xs text-slate-400">
            Draft means you are still preparing the role. Active means the job is ready to use in hiring workflows.
          </p>
        </Field>
        <div>
          <div className="mb-1 flex items-center justify-between">
            <label className="block text-xs font-medium text-slate-600">Description</label>
            <Button
              size="sm"
              variant="ghost"
              loading={jdAssistMut.isLoading}
              disabled={!form.title.trim()}
              onClick={() => jdAssistMut.mutate()}
            >
              <Sparkles className="w-3.5 h-3.5" /> AI Assist
            </Button>
          </div>
          <Textarea
            rows={5}
            value={form.description}
            onChange={e => {
              set('description', e.target.value);
              if (!e.target.value.trim()) setAiGeneratedJd(false);
            }}
            placeholder="Brief role overview or a full JD draft..."
          />
          <p className="mt-1 text-xs text-slate-400">
            {aiGeneratedJd ? 'AI-generated JD draft will be saved as the initial JD version for this job.' : 'You can type manually or let AI draft a JD here.'}
          </p>
        </div>
        <Field label="Domain Tags" hint="Comma-separated, e.g. python, backend, api">
          <Input value={form.domain_tags} onChange={e => set('domain_tags', e.target.value)} placeholder="python, backend" />
        </Field>
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="ghost" onClick={() => { resetForm(); onClose(); }}>Cancel</Button>
          <Button variant="primary" loading={mut.isLoading} onClick={() => mut.mutate()}>Create Job</Button>
        </div>
      </div>
    </Modal>
  );
}

export default function Jobs() {
  const navigate = useNavigate();
  const [showCreate, setShowCreate] = useState(false);
  const { data: jobs = [], isLoading } = useQuery<Job[]>({ queryKey: ['jobs'], queryFn: () => api.get('/jobs') });

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Jobs</h1>
          <p className="text-sm text-slate-500 mt-0.5">{jobs.length} positions</p>
        </div>
        <Button variant="primary" onClick={() => setShowCreate(true)}><Plus className="w-4 h-4" />New Job</Button>
      </div>

      {isLoading ? <Spinner /> : jobs.length === 0 ? <Empty message="No jobs yet. Create your first job to get started." /> : (
        <div className="space-y-2">
          {jobs.map(job => (
            <Card key={job.id} className="p-4 hover:shadow-md transition-shadow cursor-pointer" onClick={() => navigate(`/jobs/${job.id}`)}>
              <div className="flex items-center justify-between">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="font-semibold text-slate-900 text-sm">{job.title}</p>
                    <Badge status={job.status} />
                  </div>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {[job.department, job.location, job.experience_level].filter(Boolean).join(' · ') || 'No details'}
                    {job.keywords.length > 0 && ` · ${job.keywords.slice(0, 3).map(k => k.keyword).join(', ')}`}
                  </p>
                </div>
                <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" />
              </div>
            </Card>
          ))}
        </div>
      )}
      <CreateJobModal open={showCreate} onClose={() => setShowCreate(false)} />
    </div>
  );
}
