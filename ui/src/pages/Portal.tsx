import { useState } from 'react';
import { useQuery, useMutation } from '@tanstack/react-query';
import { ChevronRight, CheckCircle, Briefcase } from 'lucide-react';
import { api, uploadFile } from '../api/client';
import { Button, Card, Field, Input, Spinner, Empty, ErrorBanner } from '../components/ui';

type PublicJob = { id: number; title: string; department: string; location: string; description: string };
type ConsentDisclosure = { job_id: number; job_title: string; consent_disclosure: string };

function JobList({ onSelect }: { onSelect: (job: PublicJob) => void }) {
  const { data: jobs = [], isLoading } = useQuery<PublicJob[]>({
    queryKey: ['portal-jobs'],
    queryFn: () => api.get('/portal/jobs'),
  });

  if (isLoading) return <Spinner />;
  if (jobs.length === 0) return <Empty message="No open positions at the moment." />;

  return (
    <div className="space-y-3">
      {jobs.map(job => (
        <Card
          key={job.id}
          className="p-5 cursor-pointer hover:shadow-md transition-shadow"
          onClick={() => onSelect(job)}
        >
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                <Briefcase className="w-4 h-4 text-indigo-500" />
                <p className="font-semibold text-slate-900">{job.title}</p>
              </div>
              <p className="text-xs text-slate-500 mt-0.5">{[job.department, job.location].filter(Boolean).join(' · ')}</p>
              {job.description && (
                <p className="text-sm text-slate-600 mt-2 line-clamp-2">{job.description}</p>
              )}
            </div>
            <ChevronRight className="w-4 h-4 text-slate-400 shrink-0 mt-1" />
          </div>
        </Card>
      ))}
    </div>
  );
}

function ApplicationForm({ job, onBack }: { job: PublicJob; onBack: () => void }) {
  const [step, setStep] = useState<'form' | 'success'>('form');
  const [form, setForm] = useState({
    full_name: '',
    email: '',
    phone: '',
    consent_recording: false,
    consent_ai_analysis: false,
    consent_answer_capture: false,
  });
  const [resumeFile, setResumeFile] = useState<File | null>(null);
  const [err, setErr] = useState('');
  const hasAnyConsent = form.consent_recording || form.consent_ai_analysis || form.consent_answer_capture;

  const { data: disclosure } = useQuery<ConsentDisclosure>({
    queryKey: ['portal-disclosure', job.id],
    queryFn: () => api.get(`/portal/jobs/${job.id}/disclosure`),
  });

  const applyMut = useMutation({
    mutationFn: async () => {
      const candidate = await api.post('/portal/apply', {
        job_id: job.id,
        full_name: form.full_name,
        email: form.email,
        phone: form.phone,
        consent_recording: form.consent_recording,
        consent_ai_analysis: form.consent_ai_analysis,
        consent_answer_capture: form.consent_answer_capture,
      });
      if (resumeFile) {
        const fd = new FormData();
        fd.append('file', resumeFile);
        await uploadFile(`/candidates/${(candidate as any).id}/resume`, fd);
      }
      return candidate;
    },
    onSuccess: () => setStep('success'),
    onError: (e: Error) => setErr(e.message),
  });

  if (step === 'success') {
    return (
      <div className="text-center py-12 space-y-4">
        <CheckCircle className="w-14 h-14 text-emerald-500 mx-auto" />
        <div>
          <h2 className="text-xl font-bold text-slate-900">Application Submitted!</h2>
          <p className="text-sm text-slate-500 mt-1">We'll be in touch at {form.email}</p>
        </div>
        <Button variant="secondary" onClick={onBack}>View Other Positions</Button>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <button onClick={onBack} className="text-sm text-indigo-600 hover:underline">← Back to positions</button>

      <div className="bg-indigo-50 rounded-xl p-4">
        <p className="font-semibold text-indigo-900">{job.title}</p>
        <p className="text-xs text-indigo-700 mt-0.5">{[job.department, job.location].filter(Boolean).join(' · ')}</p>
      </div>

      {err && <ErrorBanner message={err} />}

      <div className="space-y-4">
        <Field label="Full Name *">
          <Input value={form.full_name} onChange={e => setForm(f => ({ ...f, full_name: e.target.value }))} placeholder="Jane Smith" />
        </Field>
        <Field label="Email *">
          <Input type="email" value={form.email} onChange={e => setForm(f => ({ ...f, email: e.target.value }))} placeholder="jane@example.com" />
        </Field>
        <Field label="Phone">
          <Input value={form.phone} onChange={e => setForm(f => ({ ...f, phone: e.target.value }))} placeholder="+1 555 0100" />
        </Field>
        <Field label="Resume (optional)">
          <div className="flex items-center gap-3">
            <label className="cursor-pointer px-4 py-2 rounded-lg border border-slate-200 text-sm text-slate-600 hover:bg-slate-50 transition-colors">
              {resumeFile ? resumeFile.name : 'Choose file…'}
              <input
                type="file"
                accept=".pdf,.docx,.txt"
                className="hidden"
                onChange={e => setResumeFile(e.target.files?.[0] ?? null)}
              />
            </label>
            {resumeFile && (
              <button onClick={() => setResumeFile(null)} className="text-xs text-slate-400 hover:text-red-400">Remove</button>
            )}
          </div>
        </Field>

        <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-3">
          <div>
            <p className="text-sm font-medium text-slate-800">Consent</p>
            <p className="mt-1 text-xs text-slate-500">
              Select at least one consent option to submit your application.
            </p>
            {disclosure?.consent_disclosure && (
              <p className="mt-2 text-xs leading-5 text-slate-500">{disclosure.consent_disclosure}</p>
            )}
          </div>

          <label className="flex items-start gap-3 text-sm text-slate-600 cursor-pointer">
            <input
              type="checkbox"
              checked={form.consent_recording}
              onChange={e => setForm(f => ({ ...f, consent_recording: e.target.checked }))}
              className="mt-0.5 accent-indigo-600"
            />
            <span>I consent to interview recording where applicable.</span>
          </label>

          <label className="flex items-start gap-3 text-sm text-slate-600 cursor-pointer">
            <input
              type="checkbox"
              checked={form.consent_ai_analysis}
              onChange={e => setForm(f => ({ ...f, consent_ai_analysis: e.target.checked }))}
              className="mt-0.5 accent-indigo-600"
            />
            <span>I consent to AI-assisted analysis of my application and interview data.</span>
          </label>

          <label className="flex items-start gap-3 text-sm text-slate-600 cursor-pointer">
            <input
              type="checkbox"
              checked={form.consent_answer_capture}
              onChange={e => setForm(f => ({ ...f, consent_answer_capture: e.target.checked }))}
              className="mt-0.5 accent-indigo-600"
            />
            <span>I consent to capture and review of my interview answers for evaluation purposes.</span>
          </label>
        </div>

        <Button
          variant="primary"
          className="w-full"
          loading={applyMut.isLoading}
          onClick={() => applyMut.mutate()}
          disabled={!form.full_name || !form.email || !hasAnyConsent}
        >
          Submit Application
        </Button>
      </div>
    </div>
  );
}

export default function Portal() {
  const [selectedJob, setSelectedJob] = useState<PublicJob | null>(null);

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 to-indigo-50 flex items-start justify-center py-12 px-4">
      <div className="w-full max-w-xl">
        <div className="text-center mb-8">
          <h1 className="text-2xl font-bold text-slate-900">Open Positions</h1>
          <p className="text-slate-500 mt-1">Find your next opportunity</p>
        </div>

        {selectedJob ? (
          <div className="bg-white rounded-2xl shadow-sm border border-slate-100 p-6">
            <ApplicationForm job={selectedJob} onBack={() => setSelectedJob(null)} />
          </div>
        ) : (
          <JobList onSelect={setSelectedJob} />
        )}
      </div>
    </div>
  );
}
