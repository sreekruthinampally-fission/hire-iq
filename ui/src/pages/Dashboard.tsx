import { useQuery } from '@tanstack/react-query';
import { Briefcase, Users, Video, TrendingUp, CheckCircle, XCircle, Pause } from 'lucide-react';
import { api } from '../api/client';
import { AnalyticsSummary } from '../api/types';
import { StatCard, Card, Spinner, Badge, SectionHeader } from '../components/ui';

export default function Dashboard() {
  const { data: analytics, isLoading } = useQuery<AnalyticsSummary>({
    queryKey: ['analytics'],
    queryFn: () => api.get('/admin/analytics'),
    retry: false,
  });

  if (isLoading) return <Spinner />;

  const dist = analytics?.stage_distribution ?? {};

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900">Dashboard</h1>
        <p className="text-sm text-slate-500 mt-0.5">Recruitment overview</p>
      </div>

      {/* KPI row */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatCard label="Total Jobs" value={analytics?.total_jobs ?? 0} icon={<Briefcase className="w-5 h-5" />} />
        <StatCard label="Candidates" value={analytics?.total_candidates ?? 0} icon={<Users className="w-5 h-5" />} />
        <StatCard label="Sessions" value={analytics?.total_sessions ?? 0} icon={<Video className="w-5 h-5" />} />
        <StatCard
          label="Avg Match Score"
          value={analytics?.avg_match_score ? `${Math.round(analytics.avg_match_score)}%` : '—'}
          icon={<TrendingUp className="w-5 h-5" />}
        />
      </div>

      {/* Outcomes + Pipeline */}
      <div className="grid md:grid-cols-2 gap-4">
        <Card className="p-5">
          <SectionHeader title="Outcomes" />
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm text-slate-700">
                <CheckCircle className="w-4 h-4 text-emerald-500" /> Hired
              </div>
              <span className="font-semibold">{analytics?.hired_count ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm text-slate-700">
                <XCircle className="w-4 h-4 text-red-400" /> Rejected
              </div>
              <span className="font-semibold">{analytics?.rejected_count ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm text-slate-700">
                <Pause className="w-4 h-4 text-amber-400" /> On Hold
              </div>
              <span className="font-semibold">{analytics?.on_hold_count ?? 0}</span>
            </div>
            {analytics?.feedback_sla_compliance_rate != null && (
              <div className="flex items-center justify-between border-t border-slate-100 pt-3">
                <span className="text-sm text-slate-600">Feedback SLA Compliance</span>
                <span className="font-semibold text-indigo-600">
                  {Math.round(analytics.feedback_sla_compliance_rate * 100)}%
                </span>
              </div>
            )}
          </div>
        </Card>

        <Card className="p-5">
          <SectionHeader title="Pipeline Distribution" />
          {Object.keys(dist).length === 0 ? (
            <p className="text-sm text-slate-400">No data yet</p>
          ) : (
            <div className="space-y-2">
              {Object.entries(dist).map(([stage, count]) => (
                <div key={stage} className="flex items-center justify-between">
                  <Badge status={stage} />
                  <span className="text-sm font-medium text-slate-700">{count as number}</span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* Per-round pass rates */}
      {(analytics?.per_round_pass_rates?.length ?? 0) > 0 && (
        <Card className="p-5">
          <SectionHeader title="Round Pass Rates" />
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {analytics!.per_round_pass_rates.map((r: any) => (
              <div key={r.round_name ?? r.round} className="bg-slate-50 rounded-lg p-3">
                <p className="text-xs text-slate-500 truncate">{r.round_name ?? r.round}</p>
                <p className="text-lg font-bold text-slate-900 mt-1">
                  {r.pass_rate != null ? `${Math.round(r.pass_rate * 100)}%` : '—'}
                </p>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
