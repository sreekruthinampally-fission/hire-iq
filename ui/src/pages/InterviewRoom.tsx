import { useState, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, ChevronDown, ChevronUp, Plus, SkipForward, RefreshCw, Upload, CheckCircle } from 'lucide-react';
import { api, uploadFile } from '../api/client';
import { InterviewSession, QuestionItem } from '../api/types';
import { Button, Badge, Card, Spinner, SectionHeader, ErrorBanner, Modal, Field, Select } from '../components/ui';

function QuestionCard({
  q,
  sessionId,
  onAnswerSaved,
}: {
  q: QuestionItem;
  sessionId: string;
  onAnswerSaved: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [answer, setAnswer] = useState(q.answer ?? '');
  const [followUps, setFollowUps] = useState<string[]>([]);
  const [err, setErr] = useState('');
  const sessionBase = `/candidates/sessions/${sessionId}`;

  const answerMut = useMutation({
    mutationFn: () => api.post(`${sessionBase}/questions/${q.id}/answer`, { answer }),
    onSuccess: () => { setErr(''); onAnswerSaved(); },
    onError: (e: Error) => setErr(e.message),
  });

  const followUpMut = useMutation({
    mutationFn: () => api.post(`${sessionBase}/questions/${q.id}/follow-ups`, {}),
    onSuccess: (data: any) => setFollowUps(data.follow_up_questions ?? []),
    onError: (e: Error) => setErr(e.message),
  });

  const overrideMut = useMutation({
    mutationFn: (action: 'skip' | 'replace') => {
      const payload = action === 'skip'
        ? { skip: true }
        : { replacement_question: q.question };
      return api.patch(`${sessionBase}/questions/${q.id}/override`, payload);
    },
    onSuccess: onAnswerSaved,
  });

  const categoryColor: Record<string, string> = {
    Technical: 'bg-blue-50 text-blue-700',
    Behavioural: 'bg-purple-50 text-purple-700',
    'Scenario-Based': 'bg-amber-50 text-amber-700',
    'Resume/Project-Based': 'bg-emerald-50 text-emerald-700',
  };

  return (
    <Card className={`p-4 transition-all ${q.is_skipped ? 'opacity-50' : ''}`}>
      <div className="flex items-start gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap mb-1">
            {q.category && (
              <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${categoryColor[q.category] ?? 'bg-slate-100 text-slate-600'}`}>
                {q.category}
              </span>
            )}
            {q.is_interviewer_added && <span className="text-xs text-indigo-500">Added</span>}
            {q.is_skipped && <span className="text-xs text-slate-400">Skipped</span>}
            {q.answer && !q.is_skipped && <CheckCircle className="w-3.5 h-3.5 text-emerald-500" />}
          </div>
          <p className="text-sm font-medium text-slate-800">{q.question}</p>
        </div>
        <button onClick={() => setExpanded(v => !v)} className="text-slate-400 hover:text-slate-600 mt-0.5 shrink-0">
          {expanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>
      </div>

      {expanded && !q.is_skipped && (
        <div className="mt-3 space-y-3">
          {err && <ErrorBanner message={err} />}
          <textarea
            className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm resize-none focus:outline-none focus:ring-2 focus:ring-indigo-300"
            rows={3}
            placeholder="Type candidate's answer…"
            value={answer}
            onChange={e => setAnswer(e.target.value)}
          />
          <div className="flex gap-2 flex-wrap">
            <Button size="sm" variant="primary" loading={answerMut.isLoading} onClick={() => answerMut.mutate()}>
              Save Answer
            </Button>
            <Button size="sm" variant="secondary" loading={followUpMut.isLoading} onClick={() => followUpMut.mutate()}>
              <RefreshCw className="w-3.5 h-3.5" /> Generate Follow-ups
            </Button>
            <Button size="sm" variant="ghost" onClick={() => overrideMut.mutate('skip')}>
              <SkipForward className="w-3.5 h-3.5" /> Skip
            </Button>
          </div>
          {followUps.length > 0 && (
            <div className="bg-indigo-50 rounded-lg p-3 space-y-1">
              <p className="text-xs font-medium text-indigo-700 mb-1">Suggested Follow-ups</p>
              {followUps.map((fq, i) => (
                <p key={i} className="text-xs text-indigo-800">• {fq}</p>
              ))}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

export default function InterviewRoom() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);

  const { data: session, isLoading } = useQuery<InterviewSession>({
    queryKey: ['session', sessionId],
    queryFn: () => api.get(`/candidates/sessions/${sessionId}`),
  });

  const [showAdd, setShowAdd] = useState(false);
  const [newQ, setNewQ] = useState({ question: '', category: 'Technical' });
  const [uploadErr, setUploadErr] = useState('');
  const questions = session?.question_items ?? [];
  const refreshSession = () => {
    qc.invalidateQueries({ queryKey: ['session', sessionId] });
  };

  const addQMut = useMutation({
    mutationFn: () => api.post(`/candidates/sessions/${sessionId}/questions/add`, { replacement_question: newQ.question }),
    onSuccess: () => { refreshSession(); setShowAdd(false); setNewQ({ question: '', category: 'Technical' }); },
  });

  const completeMut = useMutation({
    mutationFn: () => api.post(`/candidates/sessions/${sessionId}/status`, { status: 'completed' }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['session', sessionId] }); navigate(-1); },
  });

  const uploadTranscriptMut = useMutation({
    mutationFn: (file: File) => { const fd = new FormData(); fd.append('file', file); return uploadFile(`/candidates/sessions/${sessionId}/transcript`, fd); },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['session', sessionId] }); setUploadErr(''); },
    onError: (e: Error) => setUploadErr(e.message),
  });

  if (isLoading) return <Spinner />;
  if (!session) return <p>Session not found</p>;

  const active = questions.filter(q => !q.is_skipped);
  const answered = active.filter(q => q.answer);

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex items-center gap-3">
        <button onClick={() => navigate(-1)} className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-500">
          <ArrowLeft className="w-4 h-4" />
        </button>
        <div className="flex-1">
          <h1 className="text-xl font-bold text-slate-900">Interview Room</h1>
          <p className="text-xs text-slate-500 mt-0.5">Session #{session.id} · {session.interviewer_name ?? 'Unassigned'}</p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <Badge status={session.status} />
          <button onClick={() => fileRef.current?.click()} className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-500" title="Upload transcript">
            <Upload className="w-4 h-4" />
          </button>
          <input ref={fileRef} type="file" accept=".txt,.pdf,.docx,.vtt" className="hidden"
            onChange={e => { if (e.target.files?.[0]) uploadTranscriptMut.mutate(e.target.files[0]); }} />
          {session.status !== 'completed' && (
            <Button size="sm" variant="primary" loading={completeMut.isLoading} onClick={() => completeMut.mutate()}>
              Complete
            </Button>
          )}
        </div>
      </div>

      {uploadErr && <ErrorBanner message={uploadErr} />}

      {/* Progress bar */}
      <div className="bg-white rounded-xl border border-slate-100 p-4">
        <div className="flex items-center justify-between mb-2">
          <p className="text-xs text-slate-500 font-medium">Progress</p>
          <p className="text-xs text-slate-500">{answered.length} / {active.length} answered</p>
        </div>
        <div className="w-full bg-slate-100 rounded-full h-2">
          <div
            className="bg-indigo-500 h-2 rounded-full transition-all"
            style={{ width: active.length ? `${(answered.length / active.length) * 100}%` : '0%' }}
          />
        </div>
      </div>

      {/* Questions */}
      <div>
        <SectionHeader title={`Questions (${questions.length})`} action={
          <Button size="sm" variant="secondary" onClick={() => setShowAdd(true)}>
            <Plus className="w-3.5 h-3.5" /> Add Question
          </Button>
        } />
        <div className="space-y-2 mt-3">
          {questions.length === 0 ? (
            <p className="text-sm text-slate-400">No questions generated yet.</p>
          ) : (
            questions.map(q => (
              <QuestionCard key={q.id} q={q} sessionId={sessionId!} onAnswerSaved={refreshSession} />
            ))
          )}
        </div>
      </div>

      {/* Add Question Modal */}
      <Modal open={showAdd} onClose={() => setShowAdd(false)} title="Add Question">
        <div className="space-y-4">
          <Field label="Question">
            <textarea
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm resize-none"
              rows={3}
              value={newQ.question}
              onChange={e => setNewQ(q => ({ ...q, question: e.target.value }))}
              placeholder="Type your question…"
            />
          </Field>
          <Field label="Category">
            <Select value={newQ.category} onChange={e => setNewQ(q => ({ ...q, category: e.target.value }))}>
              {['Technical', 'Behavioural', 'Scenario-Based', 'Resume/Project-Based'].map(c => (
                <option key={c} value={c}>{c}</option>
              ))}
            </Select>
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setShowAdd(false)}>Cancel</Button>
            <Button variant="primary" loading={addQMut.isLoading} onClick={() => addQMut.mutate()}>Add</Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
