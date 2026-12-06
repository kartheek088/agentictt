import React from 'react';
import { Lock, Trash2, ToggleLeft, ToggleRight } from 'lucide-react';
import { api } from '../services/api';
import type { CustomConstraint } from '../types';

interface ConstraintsPageProps {
  constraints: CustomConstraint[];
  onRefresh: () => Promise<void>;
}

const FUNDAMENTAL_RULES = [
  'No faculty member can teach multiple classes simultaneously.',
  'No student section can attend multiple classes simultaneously.',
  'No classroom or laboratory can host multiple sessions simultaneously.',
  'All required weekly subject periods and sessions must be allocated.',
  'Faculty availability and daily/weekly workload limits must be respected.',
  'Room capacity and subject-room compatibility (theory vs lab) must be satisfied.',
  'Laboratory sessions must occupy consecutive periods without crossing lunch or day boundaries.',
  'Fixed and locked sessions must remain unchanged.',
];

const SOFT_OBJECTIVES = [
  'Distribute subject sessions across different working days.',
  'Minimize unnecessary student free periods (mid-day gaps).',
  'Avoid more than 2 consecutive teaching periods for faculty.',
  'Avoid consecutive theory periods of the same subject on the same day.',
  'Preserve existing allocations during timetable modifications.',
];

export const ConstraintsPage: React.FC<ConstraintsPageProps> = ({ constraints, onRefresh }) => {
  const handleToggle = async (c: CustomConstraint) => {
    await api.updateConstraint(c.id, { is_active: !c.is_active });
    await onRefresh();
  };

  const handleDelete = async (id: number) => {
    await api.deleteConstraint(id);
    await onRefresh();
  };

  return (
    <div className="p-6 space-y-6 max-w-5xl mx-auto">
      <div>
        <h1 className="text-lg font-semibold text-slate-100">Scheduling Constraints</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Fundamental safety rules, soft optimization objectives, and user-defined constraints
        </p>
      </div>

      <div className="grid md:grid-cols-2 gap-4">
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-200 mb-3">
            <Lock className="h-3.5 w-3.5 text-indigo-400" />
            <span>Fundamental Hard Constraints (Mandatory)</span>
          </div>
          <ul className="space-y-1.5 text-xs text-slate-400 list-disc pl-4">
            {FUNDAMENTAL_RULES.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4">
          <div className="text-xs font-semibold text-slate-200 mb-3">
            Configurable Soft Optimization Objectives
          </div>
          <ul className="space-y-1.5 text-xs text-slate-400 list-disc pl-4">
            {SOFT_OBJECTIVES.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      </div>

      <div className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden">
        <div className="border-b border-slate-800 px-4 py-2.5 text-xs font-semibold text-slate-200">
          User-Added & Agent Constraints ({constraints.length})
        </div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
            <tr>
              <th className="px-4 py-2">Type</th>
              <th className="px-4 py-2">Hardness</th>
              <th className="px-4 py-2">Entities / Slot</th>
              <th className="px-4 py-2">Description</th>
              <th className="px-4 py-2">Status</th>
              <th className="px-4 py-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {constraints.map((c) => (
              <tr key={c.id} className="hover:bg-slate-900/40">
                <td className="px-4 py-2.5 font-mono text-slate-200">{c.constraint_type}</td>
                <td className="px-4 py-2.5">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] uppercase ${
                      c.hardness === 'hard'
                        ? 'bg-rose-950/60 text-rose-300 border border-rose-800/50'
                        : 'bg-sky-950/60 text-sky-300 border border-sky-800/50'
                    }`}
                  >
                    {c.hardness}
                  </span>
                </td>
                <td className="px-4 py-2.5 text-slate-300">
                  {[
                    c.section_name,
                    c.subject_code,
                    c.faculty_name,
                    c.room_name,
                    c.day,
                    c.periods?.length ? `P${c.periods.join(',')}` : null,
                  ]
                    .filter(Boolean)
                    .join(' • ') || 'Global'}
                </td>
                <td className="px-4 py-2.5 text-slate-400">{c.description}</td>
                <td className="px-4 py-2.5">
                  <button
                    onClick={() => handleToggle(c)}
                    className="inline-flex items-center gap-1 text-slate-300 hover:text-white"
                  >
                    {c.is_active ? (
                      <>
                        <ToggleRight className="h-4 w-4 text-emerald-400" />
                        <span className="text-emerald-400">Active</span>
                      </>
                    ) : (
                      <>
                        <ToggleLeft className="h-4 w-4 text-slate-500" />
                        <span className="text-slate-500">Inactive</span>
                      </>
                    )}
                  </button>
                </td>
                <td className="px-4 py-2.5 text-right">
                  <button
                    onClick={() => handleDelete(c.id)}
                    className="text-slate-400 hover:text-rose-400"
                    title="Delete constraint"
                  >
                    <Trash2 className="h-3.5 w-3.5 inline" />
                  </button>
                </td>
              </tr>
            ))}
            {constraints.length === 0 && (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-slate-500">
                  No custom constraints added yet. Add constraints via natural language in the AI Workspace.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
