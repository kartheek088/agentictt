import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, CalendarClock, Pencil, Check, X } from 'lucide-react';
import { api } from '../services/api';
import type { FacultyWorkloadItem } from '../types';

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'];

export const WorkloadPage: React.FC = () => {
  const [items, setItems] = useState<FacultyWorkloadItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [editDay, setEditDay] = useState(5);
  const [editWeek, setEditWeek] = useState(20);
  const [editConsec, setEditConsec] = useState(2);

  const loadWorkload = () =>
    api
      .getFacultyWorkload()
      .then(setItems)
      .finally(() => setLoading(false));

  useEffect(() => {
    loadWorkload();
  }, []);

  const startEdit = (f: FacultyWorkloadItem) => {
    setEditingId(f.faculty_id);
    setEditDay(f.max_periods_per_day);
    setEditWeek(f.max_periods_per_week);
    setEditConsec(f.max_consecutive_theory_limit);
  };

  const saveEdit = async (id: number) => {
    await api.updateFaculty(id, {
      max_periods_per_day: editDay,
      max_periods_per_week: editWeek,
      max_consecutive_theory: editConsec,
    });
    setEditingId(null);
    await loadWorkload();
  };

  const filtered = items.filter((f) =>
    f.name.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="p-6 space-y-5 max-w-7xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Faculty Workload & Policies</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Consolidated cross-batch teaching load, daily distribution, consecutive theory runs, meetings, and remaining capacity
          </p>
        </div>
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter faculty..."
          className="rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200"
        />
      </div>

      {loading ? (
        <div className="text-xs text-slate-400">Loading faculty workload...</div>
      ) : (
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-2.5">Faculty</th>
                <th className="px-3 py-2.5">Declared / Allocated</th>
                <th className="px-3 py-2.5">Limits (Day / Wk / Consec)</th>
                <th className="px-3 py-2.5">Mon–Fri Distribution</th>
                <th className="px-3 py-2.5">Consecutive Theory</th>
                <th className="px-3 py-2.5">Meetings</th>
                <th className="px-4 py-2.5">Responsibilities & External</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filtered.map((f) => {
                const overDaily = Object.values(f.daily_distribution).some(
                  (v) => v > f.max_periods_per_day
                );
                const overConsec = f.excessive_consecutive_days.length > 0;
                return (
                  <tr key={f.faculty_id} className="hover:bg-slate-900/40 align-top">
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-200">{f.name}</div>
                      <div className="text-[11px] text-slate-400">
                        {f.is_hod ? 'HOD • ' : ''}
                        {f.designation}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-slate-300 space-y-0.5">
                      <div>
                        <span className="text-slate-400">Allocated:</span>{' '}
                        <span className="font-semibold text-slate-100">{f.allocated_periods} hrs/wk</span>
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Declared: {f.declared_workload_hours || '—'} hrs/wk • Remaining:{' '}
                        <span className="text-slate-200 font-medium">{f.remaining_weekly_capacity} hrs</span>
                      </div>
                      <div className="text-[11px] text-slate-500">{f.lab_periods} lab hrs</div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-slate-300">
                      {editingId === f.faculty_id ? (
                        <div className="flex items-center gap-1">
                          <input
                            type="number"
                            min={1}
                            max={10}
                            value={editDay}
                            onChange={(e) => setEditDay(Number(e.target.value))}
                            title="Max periods/day"
                            className="w-10 rounded border border-slate-700 bg-slate-950 px-1 py-0.5 text-slate-100"
                          />
                          <input
                            type="number"
                            min={1}
                            max={45}
                            value={editWeek}
                            onChange={(e) => setEditWeek(Number(e.target.value))}
                            title="Max periods/week"
                            className="w-11 rounded border border-slate-700 bg-slate-950 px-1 py-0.5 text-slate-100"
                          />
                          <input
                            type="number"
                            min={1}
                            max={10}
                            value={editConsec}
                            onChange={(e) => setEditConsec(Number(e.target.value))}
                            title="Max consecutive theory"
                            className="w-10 rounded border border-slate-700 bg-slate-950 px-1 py-0.5 text-slate-100"
                          />
                          <button
                            onClick={() => saveEdit(f.faculty_id)}
                            className="text-emerald-400 hover:text-emerald-300"
                            title="Save policy"
                          >
                            <Check className="h-3.5 w-3.5" />
                          </button>
                          <button
                            onClick={() => setEditingId(null)}
                            className="text-slate-400 hover:text-slate-200"
                            title="Cancel"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center gap-1.5">
                          <span>
                            {f.max_periods_per_day}/d • {f.max_periods_per_week}/w • ≤{f.max_consecutive_theory_limit}th
                          </span>
                          <button
                            onClick={() => startEdit(f)}
                            className="text-slate-500 hover:text-indigo-400"
                            title="Edit faculty policy limits"
                          >
                            <Pencil className="h-3 w-3" />
                          </button>
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex gap-1">
                        {DAYS.map((d) => {
                          const cnt = f.daily_distribution[d] || 0;
                          const bad = cnt > f.max_periods_per_day;
                          return (
                            <span
                              key={d}
                              title={`${d}: ${cnt}`}
                              className={`w-6 text-center rounded py-0.5 text-[11px] font-mono ${
                                bad
                                  ? 'bg-rose-950/60 text-rose-300 border border-rose-700/50'
                                  : 'bg-slate-800 text-slate-200'
                              }`}
                            >
                              {cnt}
                            </span>
                          );
                        })}
                      </div>
                      {overDaily && (
                        <div className="text-[10px] text-rose-400 mt-1">Exceeds daily limit</div>
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      {overConsec ? (
                        <span className="inline-flex items-center gap-1 text-rose-400">
                          <AlertTriangle className="h-3.5 w-3.5" /> Max {f.max_consecutive_theory_observed}
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-emerald-400">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Max {f.max_consecutive_theory_observed}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-slate-300">
                      {f.meetings.length > 0 ? (
                        <div className="space-y-0.5">
                          {f.meetings.map((m) => (
                            <div key={m.id} className="flex items-center gap-1 text-[11px] text-indigo-300">
                              <CalendarClock className="h-3 w-3 shrink-0" />
                              <span>
                                {m.day.slice(0, 3)} P{m.start_period} ({m.title})
                              </span>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <span className="text-slate-500">—</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-[11px] text-slate-400 max-w-xs">
                      <div className={expandedId === f.faculty_id ? '' : 'line-clamp-2'}>
                        {f.responsibilities || '—'}
                      </div>
                      {f.responsibilities && (
                        <button
                          type="button"
                          onClick={() => setExpandedId(expandedId === f.faculty_id ? null : f.faculty_id)}
                          className="mt-1 text-[10px] text-indigo-400 hover:text-indigo-300 underline"
                        >
                          {expandedId === f.faculty_id ? 'Hide details' : 'View full details'}
                        </button>
                      )}
                      {f.external_commitments.length > 0 && (
                        <div className="mt-1 text-amber-300/90">
                          External: {f.external_commitments.map((e) => `${e.department} Sem ${e.semester} (${e.hours}h)`).join(', ')}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
