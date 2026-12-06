import React from 'react';
import {
  Users,
  BookOpen,
  GraduationCap,
  Building2,
  FlaskConical,
  CheckCircle2,
  AlertTriangle,
  SlidersHorizontal,
  Sparkles,
  CalendarClock,
  FileWarning,
} from 'lucide-react';
import type { DashboardStats, NavPage } from '../types';

interface OverviewPageProps {
  stats: DashboardStats | null;
  onNavigate: (page: NavPage) => void;
}

export const OverviewPage: React.FC<OverviewPageProps> = ({ stats, onNavigate }) => {
  if (!stats) {
    return <div className="p-6 text-sm text-slate-400">Loading academic overview...</div>;
  }

  const cards = [
    { label: 'Departments', value: stats.departments_count, icon: Building2 },
    { label: 'Faculty Members', value: stats.faculty_count, icon: Users },
    { label: 'Student Sections', value: stats.sections_count, icon: GraduationCap },
    { label: 'Subjects', value: stats.subjects_count, icon: BookOpen },
    { label: 'Classrooms', value: stats.classrooms_count, icon: Building2 },
    { label: 'Laboratories', value: stats.laboratories_count, icon: FlaskConical },
    { label: 'Teaching Assignments', value: stats.teaching_assignments_count, icon: BookOpen },
    { label: 'Active Constraints', value: stats.active_constraints_count, icon: SlidersHorizontal },
    { label: 'Scheduled Meetings', value: stats.meetings_count, icon: CalendarClock },
    { label: 'Data Discrepancies', value: stats.discrepancies_count, icon: FileWarning },
  ];

  const activeTt = stats.active_timetable;

  return (
    <div className="p-6 space-y-6 max-w-6xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">System Overview</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Live academic inventory and timetable validation status from SQLite
          </p>
        </div>
        <button
          onClick={() => onNavigate('workspace')}
          className="inline-flex items-center gap-2 rounded-md bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-500 transition-colors"
        >
          <Sparkles className="h-3.5 w-3.5" />
          Open AI Workspace
        </button>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <div
              key={c.label}
              className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 flex items-center justify-between"
            >
              <div>
                <div className="text-xs text-slate-400">{c.label}</div>
                <div className="text-2xl font-semibold text-slate-100 mt-1">{c.value}</div>
              </div>
              <Icon className="h-5 w-5 text-slate-500" />
            </div>
          );
        })}
      </div>

      <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-5">
        <h2 className="text-sm font-semibold text-slate-200 mb-3">Active Timetable Status</h2>
        {activeTt ? (
          <div className="flex flex-wrap items-center justify-between gap-4 text-xs">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-slate-100 text-sm">
                  Version v{activeTt.version}
                </span>
                <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300 font-mono">
                  {activeTt.status}
                </span>
                {activeTt.validation_status === 'valid' ? (
                  <span className="inline-flex items-center gap-1 text-emerald-400">
                    <CheckCircle2 className="h-3.5 w-3.5" /> Validated (0 violations)
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-rose-400">
                    <AlertTriangle className="h-3.5 w-3.5" /> {activeTt.violation_count} violations
                  </span>
                )}
              </div>
              <div className="text-slate-400">
                {activeTt.allocation_count} scheduled sessions • Solved in{' '}
                {activeTt.solver_duration_ms.toFixed(0)} ms • {activeTt.notes}
              </div>
            </div>
            <button
              onClick={() => onNavigate('timetables')}
              className="rounded-md border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
            >
              Inspect Versions
            </button>
          </div>
        ) : (
          <div className="text-xs text-slate-400">
            No active timetable generated yet. Go to AI Workspace to generate one.
          </div>
        )}
      </div>
    </div>
  );
};
