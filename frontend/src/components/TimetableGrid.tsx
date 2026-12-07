import React from 'react';
import { Lock, FlaskConical, CalendarClock } from 'lucide-react';
import type { AcademicConfig, Allocation, Meeting } from '../types';

interface TimetableGridProps {
  allocations: Allocation[];
  config: AcademicConfig | null;
  periodsPerDay?: number;
  selectedSession?: Allocation | null;
  onSelectSession?: (alloc: Allocation) => void;
  viewMode?: 'section' | 'faculty' | 'room';
  meetings?: Meeting[];
}

const SUBJECT_PALETTE = [
  'bg-indigo-950/60 border-indigo-700/50 text-indigo-100',
  'bg-sky-950/60 border-sky-700/50 text-sky-100',
  'bg-emerald-950/60 border-emerald-700/50 text-emerald-100',
  'bg-amber-950/50 border-amber-700/50 text-amber-100',
  'bg-violet-950/60 border-violet-700/50 text-violet-100',
  'bg-teal-950/60 border-teal-700/50 text-teal-100',
  'bg-rose-950/50 border-rose-700/50 text-rose-100',
  'bg-cyan-950/60 border-cyan-700/50 text-cyan-100',
];

function getSubjectStyle(code: string, isLab: boolean): string {
  let hash = 0;
  for (let i = 0; i < code.length; i++) {
    hash = (hash * 31 + code.charCodeAt(i)) >>> 0;
  }
  const base = SUBJECT_PALETTE[hash % SUBJECT_PALETTE.length];
  return isLab ? `${base} ring-1 ring-inset ring-indigo-400/20` : base;
}

export const TimetableGrid: React.FC<TimetableGridProps> = ({
  allocations,
  config,
  periodsPerDay,
  selectedSession,
  onSelectSession,
  viewMode = 'section',
  meetings = [],
}) => {
  const days = config?.working_days || ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'];
  const maxPeriodInData = allocations.reduce(
    (acc, a) => Math.max(acc, a.start_period + a.duration - 1),
    0
  );
  const pCount = periodsPerDay || Math.max(8, maxPeriodInData, config?.periods_per_day || 8);
  const timings = new Map(config?.period_timings?.map((t) => [t.period, `${t.start}–${t.end}`]) || []);
  const breaksByAfter = new Map(
    (config?.breaks || []).map((b) => [b.after_period, b])
  );
  if (breaksByAfter.size === 0 && config) {
    breaksByAfter.set(config.lunch_after_period, {
      after_period: config.lunch_after_period,
      label: 'Lunch',
      start: config.lunch_start,
      end: config.lunch_end,
    });
  }

  // Build ordered columns including Breaks/Lunch/Gap (not after final period)
  const columns: Array<{ type: 'period'; period: number } | { type: 'break'; label: string; time: string }> = [];
  for (let p = 1; p <= pCount; p++) {
    columns.push({ type: 'period', period: p });
    const br = breaksByAfter.get(p);
    if (br && p < pCount) {
      columns.push({ type: 'break', label: br.label, time: `${br.start}–${br.end}` });
    }
  }

  // Index allocations by (day, start_period) -> Allocation[] (supports parallel subgroup labs!)
  const startMap = new Map<string, Allocation[]>();
  const coveredSet = new Set<string>();
  for (const a of allocations) {
    const key = `${a.day}:${a.start_period}`;
    const list = startMap.get(key) || [];
    list.push(a);
    startMap.set(key, list);
    for (let offset = 1; offset < a.duration; offset++) {
      coveredSet.add(`${a.day}:${a.start_period + offset}`);
    }
  }
  const meetingStartMap = new Map<string, Meeting[]>();
  for (const m of meetings) {
    const key = `${m.day}:${m.start_period}`;
    const list = meetingStartMap.get(key) || [];
    list.push(m);
    meetingStartMap.set(key, list);
    for (let offset = 1; offset < m.duration_periods; offset++) {
      coveredSet.add(`${m.day}:${m.start_period + offset}`);
    }
  }

  // Build legend
  const legendMap = new Map<string, Allocation>();
  for (const a of allocations) {
    const k = `${a.subject_code}:${a.faculty_name}`;
    if (!legendMap.has(k)) legendMap.set(k, a);
  }

  return (
    <div className="space-y-3 min-w-0">
      <div className="w-full overflow-x-auto rounded-lg border border-slate-800 bg-slate-900/60">
        <table className="w-full border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-slate-800 bg-slate-900">
              <th className="sticky left-0 z-20 w-24 bg-slate-900 px-3 py-2 font-semibold text-slate-300 border-r border-slate-800">
                Day
              </th>
              {columns.map((col, idx) =>
                col.type === 'break' ? (
                  <th
                    key={`br-${idx}`}
                    className="w-9 px-1 py-2 text-center font-medium text-slate-400 bg-slate-950/80 border-r border-slate-800"
                    title={col.time}
                  >
                    <div className="text-[10px]">{col.label}</div>
                  </th>
                ) : (
                  <th
                    key={`p-${col.period}`}
                    className="min-w-[100px] px-1.5 py-2 text-center font-semibold text-slate-300 border-r border-slate-800 last:border-r-0"
                  >
                    <div>P{col.period}</div>
                    {timings.get(col.period) && (
                      <div className="text-[9px] font-normal text-slate-500">
                        {timings.get(col.period)}
                      </div>
                    )}
                  </th>
                )
              )}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/80">
            {days.map((day, dayIdx) => (
              <tr key={day} className="hover:bg-slate-900/40">
                <td className="sticky left-0 z-10 bg-slate-900 px-3 py-2 font-medium text-slate-200 border-r border-slate-800">
                  {day}
                </td>
                {columns.map((col, colIdx) => {
                  if (col.type === 'break') {
                    if (dayIdx === 0) {
                      return (
                        <td
                          key={`br-cell-${colIdx}`}
                          rowSpan={days.length}
                          className="border-r border-slate-800 bg-slate-950/60 text-center align-middle"
                        >
                          <span className="inline-block -rotate-90 text-[9px] font-semibold tracking-widest text-slate-500 uppercase whitespace-nowrap">
                            {col.label}
                          </span>
                        </td>
                      );
                    }
                    return null;
                  }

                  const key = `${day}:${col.period}`;
                  const slotList = startMap.get(key) || [];
                  const slotMeetings = meetingStartMap.get(key) || [];
                  if (slotList.length === 0 && slotMeetings.length === 0 && coveredSet.has(key)) {
                    return null;
                  }

                  if (slotList.length === 0 && slotMeetings.length === 0) {
                    return (
                      <td
                        key={`${day}-${colIdx}`}
                        className="h-16 px-1.5 py-1 border-r border-slate-800/70 last:border-r-0 text-center text-slate-700"
                      >
                        —
                      </td>
                    );
                  }

                  const maxDur = Math.max(
                    ...slotList.map((a) => a.duration),
                    ...slotMeetings.map((m) => m.duration_periods)
                  );

                  // Count how many break columns fall inside [col.period, col.period + maxDur - 1]
                  let extraBreakCols = 0;
                  for (let p = col.period; p < col.period + maxDur - 1; p++) {
                    if (breaksByAfter.has(p)) extraBreakCols++;
                  }

                  return (
                    <td
                      key={`${day}-${colIdx}`}
                      colSpan={maxDur + extraBreakCols}
                      className="h-16 p-1 border-r border-slate-800/70 last:border-r-0 align-top"
                    >
                      <div className="flex flex-col gap-1 h-full">
                        {slotMeetings.map((m) => (
                          <div
                            key={`mt-${m.id}`}
                            className="w-full flex-1 rounded border border-amber-600/60 bg-amber-950/50 px-2 py-1 text-left text-amber-100 flex flex-col justify-between"
                          >
                            <div className="flex items-center justify-between gap-1">
                              <span className="font-semibold text-[11px] truncate">{m.title}</span>
                              <CalendarClock className="h-3 w-3 shrink-0 text-amber-300" />
                            </div>
                            <div className="flex items-center justify-between gap-1 text-[10px] text-amber-200/80">
                              <span className="truncate">Meeting ({m.duration_minutes}m)</span>
                              <span className="shrink-0 font-mono text-[9px]">{m.room_name || 'Dept'}</span>
                            </div>
                          </div>
                        ))}
                        {slotList.map((alloc, aIdx) => {
                          const isLab = alloc.subject_type === 'laboratory';
                          const isSelected =
                            selectedSession &&
                            selectedSession.section_id === alloc.section_id &&
                            selectedSession.day === alloc.day &&
                            selectedSession.start_period === alloc.start_period &&
                            selectedSession.subject_id === alloc.subject_id;
                          const label = alloc.subject_short_code || alloc.subject_code;

                          return (
                            <button
                              key={`${alloc.subject_code}-${alloc.subgroup}-${aIdx}`}
                              type="button"
                              onClick={() => onSelectSession?.(alloc)}
                              className={`w-full flex-1 rounded border px-2 py-1 text-left transition-all flex flex-col justify-between ${getSubjectStyle(
                                label,
                                isLab
                              )} ${
                                isSelected
                                  ? 'ring-2 ring-indigo-400 border-indigo-400'
                                  : 'hover:brightness-110'
                              }`}
                            >
                              <div className="flex items-center justify-between gap-1">
                                <span className="font-semibold text-[11px] truncate">
                                  {label}
                                  {alloc.subgroup && alloc.subgroup !== 'ALL' ? ` (${alloc.subgroup})` : ''}
                                </span>
                                <div className="flex items-center gap-1 shrink-0">
                                  {isLab && <FlaskConical className="h-3 w-3 opacity-80" />}
                                  {alloc.is_locked && <Lock className="h-3 w-3 opacity-80" />}
                                </div>
                              </div>
                              <div className="flex items-center justify-between gap-1 text-[10px] opacity-80">
                                <span className="truncate">
                                  {viewMode === 'faculty' ? alloc.section_name : alloc.faculty_name}
                                </span>
                                <span className="shrink-0 font-mono text-[9px]">
                                  {viewMode === 'room' ? alloc.section_name : alloc.room_name}
                                </span>
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Compact Legend */}
      {legendMap.size > 0 && (
        <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3">
          <div className="text-[11px] font-semibold text-slate-300 mb-2">Course & Faculty Legend</div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-x-4 gap-y-1 text-[11px]">
            {Array.from(legendMap.values()).map((a, idx) => (
              <div key={idx} className="flex items-center justify-between gap-2 text-slate-400 truncate">
                <span className="truncate">
                  <span className="font-mono text-slate-200">{a.subject_short_code || a.subject_code}</span>{' '}
                  <span className="text-slate-500">({a.subject_code})</span> — {a.subject_name}
                </span>
                <span className="text-slate-300 shrink-0">{a.faculty_name}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
