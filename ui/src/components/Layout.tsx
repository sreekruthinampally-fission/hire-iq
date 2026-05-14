import { useState } from 'react';
import { NavLink, Outlet } from 'react-router-dom';
import {
  LayoutDashboard, Briefcase, Users, MessageSquare,
  Settings, Globe
} from 'lucide-react';
import { setAuthContext, getAuthContext, UserRole } from '../api/client';

const nav = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/jobs', label: 'Jobs', icon: Briefcase },
  { to: '/candidates', label: 'Candidates', icon: Users },
  { to: '/feedback', label: 'Feedback', icon: MessageSquare },
  { to: '/admin', label: 'Admin', icon: Settings },
  { to: '/portal', label: 'Portal', icon: Globe },
];

const roles: { value: UserRole; label: string }[] = [
  { value: 'admin', label: 'Admin' },
  { value: 'ta', label: 'TA' },
  { value: 'interviewer', label: 'Interviewer' },
  { value: 'hiring_manager', label: 'Hiring Manager' },
];

export default function Layout() {
  const [role, setRole] = useState<UserRole>(getAuthContext().role as UserRole);

  const handleRoleChange = (r: UserRole) => {
    setRole(r);
    const names: Record<UserRole, [string, string]> = {
      admin: ['Admin User', 'admin@hireiq.com'],
      ta: ['TA User', 'ta@hireiq.com'],
      interviewer: ['Interviewer', 'interviewer@hireiq.com'],
      hiring_manager: ['Hiring Manager', 'hm@hireiq.com'],
    };
    setAuthContext(r, ...names[r]);
  };

  return (
    <div className="flex h-screen overflow-hidden">
      {/* Sidebar */}
      <aside className="w-56 bg-slate-900 flex flex-col shrink-0">
        <div className="px-5 py-5 border-b border-slate-800">
          <p className="text-indigo-400 font-bold text-lg tracking-tight">Hire<span className="text-white">IQ</span></p>
          <p className="text-slate-500 text-xs mt-0.5">Recruitment Platform</p>
        </div>
        <nav className="flex-1 px-3 py-4 space-y-0.5 overflow-y-auto">
          {nav.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-indigo-600 text-white'
                    : 'text-slate-400 hover:bg-slate-800 hover:text-white'
                }`
              }
            >
              <Icon className="w-4 h-4" />
              {label}
            </NavLink>
          ))}
        </nav>
        {/* Role selector */}
        <div className="p-3 border-t border-slate-800">
          <p className="text-xs text-slate-500 mb-1 px-1">Viewing as</p>
          <select
            value={role}
            onChange={e => handleRoleChange(e.target.value as UserRole)}
            className="w-full bg-slate-800 text-slate-200 text-xs rounded-lg px-2 py-1.5 border border-slate-700 focus:outline-none focus:ring-1 focus:ring-indigo-500"
          >
            {roles.map(r => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
        </div>
      </aside>

      {/* Main content */}
      <main className="flex-1 overflow-y-auto">
        <div className="max-w-7xl mx-auto px-6 py-6">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
