import React, { useEffect, useState } from 'react';
import { CheckCircle2, AlertTriangle, Download, ShieldCheck } from 'lucide-react';
import { api } from '../services/api';
import { TimetableGrid } from '../components/TimetableGrid';
import type {
  AcademicConfig,
  Faculty,
  Meeting,
  Room,
  Section,
  Timetable,
  TimetableSummary,
  ValidationReport,
} from '../types';

interface TimetablesPageProps {
  activeTimetable: Timetable | null;
  timetablesList: TimetableSummary[];
  sections: Section[];
  faculty: Faculty[];
  rooms: Room[];
  config: AcademicConfig | null;
  onRefresh: (timetableId?: number) => Promise<void>;
}

export const TimetablesPage: React.FC<TimetablesPageProps> = ({
  activeTimetable,
  timetablesList,
  sections,
  faculty,
  rooms,
  config,
  onRefresh,
}) => {
  const [viewMode, setViewMode] = useState<'section' | 'faculty' | 'room'>('section');
  const [filterId, setFilterId] = useState<number | null>(null);
  const [validationResult, setValidationResult] = useState<ValidationReport | null>(null);
  const [validating, setValidating] = useState(false);
  const [meetings, setMeetings] = useState<Meeting[]>([]);

  useEffect(() => {
    api.listMeetings().then(setMeetings).catch(() => {});
  }, [activeTimetable?.id]);

  const entityOptions =
    viewMode === 'section'
      ? sections.map((s) => ({ id: s.id, label: s.name }))
      : viewMode === 'faculty'
      ? faculty.map((f) => ({ id: f.id, label: f.name }))
      : rooms.map((r) => ({ id: r.id, label: `${r.name} (${r.room_type})` }));

  const effectiveFilterId =
    filterId && entityOptions.some((o) => o.id === filterId)
      ? filterId
      : entityOptions[0]?.id ?? null;

  const filteredAllocations = (activeTimetable?.allocations || []).filter((a) => {
    if (effectiveFilterId === null) return true;
    if (viewMode === 'section') return a.section_id === effectiveFilterId;
    if (viewMode === 'faculty') return a.faculty_id === effectiveFilterId;
    return a.room_id === effectiveFilterId;
  });

  const filteredMeetings =
    effectiveFilterId === null
      ? []
      : meetings.filter((m) => {
          if (m.status !== 'scheduled') return false;
          if (viewMode === 'faculty') return m.required_attendee_ids.includes(effectiveFilterId);
          if (viewMode === 'room') return m.room_id === effectiveFilterId;
          return false;
        });

  const handleValidate = async (id: number) => {
    setValidating(true);
    try {
      const rep = await api.validateTimetable(id);
      setValidationResult(rep);
      await onRefresh(id);
    } finally {
      setValidating(false);
    }
  };

  const handleActivate = async (id: number) => {
    await api.activateTimetable(id);
    setValidationResult(null);
    await onRefresh(id);
  };

  const report = validationResult || activeTimetable?.validation_report;

  return (
    <div className="p-4 sm:p-6 space-y-6 w-full max-w-7xl mx-auto min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Timetables & Versions</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Inspect section, faculty, and room schedules, run independent validation, and export to Excel
          </p>
        </div>
        {activeTimetable && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => handleValidate(activeTimetable.id)}
              disabled={validating}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
            >
              <ShieldCheck className="h-3.5 w-3.5 text-indigo-400" />
              {validating ? 'Checking...' : 'Check Clashes'}
            </button>
            {viewMode === 'section' && effectiveFilterId !== null && (
              <a
                href={api.getExportUrl(activeTimetable.id, effectiveFilterId)}
                download
                className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
              >
                <Download className="h-3.5 w-3.5" />
                Download Class (.xlsx)
              </a>
            )}
            <a
              href={api.getExportUrl(activeTimetable.id)}
              download
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
            >
              <Download className="h-3.5 w-3.5" />
              Download All (.xlsx)
            </a>
          </div>
        )}
      </div>

      {/* View Mode & Entity Filter */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="inline-flex rounded-md border border-slate-800 bg-slate-900 p-0.5 text-xs">
          {(['section', 'faculty', 'room'] as const).map((mode) => (
            <button
              key={mode}
              onClick={() => {
                setViewMode(mode);
                setFilterId(null);
              }}
              className={`rounded px-3 py-1 capitalize transition-colors ${
                viewMode === mode
                  ? 'bg-indigo-600 text-white'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {mode}-wise
            </button>
          ))}
        </div>

        <select
          value={effectiveFilterId ?? ''}
          onChange={(e) => setFilterId(Number(e.target.value))}
          className="rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200"
        >
          {entityOptions.map((o) => (
            <option key={o.id} value={o.id}>
              {o.label}
            </option>
          ))}
        </select>
      </div>

      {activeTimetable ? (
        <TimetableGrid
          allocations={filteredAllocations}
          config={config}
          viewMode={viewMode}
          meetings={filteredMeetings}
        />
      ) : (
        <div className="rounded-lg border border-dashed border-slate-800 p-8 text-center text-xs text-slate-500">
          No timetable generated yet.
        </div>
      )}

      {/* Validation Report */}
      {report && (
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold">
            {report.is_valid ? (
              <>
                <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                <span className="text-emerald-300">
                  Independent Validator: Conflict-Free (0 violations)
                </span>
              </>
            ) : (
              <>
                <AlertTriangle className="h-4 w-4 text-rose-400" />
                <span className="text-rose-300">
                  Independent Validator: {report.violation_count} violations detected
                </span>
              </>
            )}
          </div>
          {report.violations?.length > 0 && (
            <ul className="space-y-1 text-xs text-rose-200 list-disc pl-5">
              {report.violations.map((v, i) => (
                <li key={i}>
                  <span className="font-mono text-rose-400">[{v.category}]</span> {v.description}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Version History */}
      <div className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden">
        <div className="border-b border-slate-800 px-4 py-2.5 text-xs font-semibold text-slate-200">
          Saved Timetable Versions ({timetablesList.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-2">Version</th>
                <th className="px-4 py-2">Solver</th>
                <th className="px-4 py-2">Validation</th>
                <th className="px-4 py-2">Sessions</th>
                <th className="px-4 py-2">Notes</th>
                <th className="px-4 py-2 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {timetablesList.map((tt) => (
                <tr key={tt.id} className="hover:bg-slate-900/40">
                  <td className="px-4 py-2.5 font-medium text-slate-200">
                    v{tt.version}{' '}
                    {tt.is_active && (
                      <span className="ml-1.5 rounded bg-indigo-600/30 px-1.5 py-0.5 text-[10px] text-indigo-300">
                        Active
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-slate-300">
                    {tt.status} ({tt.solver_duration_ms.toFixed(0)}ms)
                  </td>
                  <td className="px-4 py-2.5">
                    <span
                      className={
                        tt.validation_status === 'valid' ? 'text-emerald-400' : 'text-rose-400'
                      }
                    >
                      {tt.validation_status}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-slate-300">{tt.allocation_count}</td>
                  <td className="px-4 py-2.5 text-slate-400 max-w-xs truncate">{tt.notes}</td>
                  <td className="px-4 py-2.5 text-right space-x-2">
                    {!tt.is_active && (
                      <button
                        onClick={() => handleActivate(tt.id)}
                        className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
                      >
                        Activate
                      </button>
                    )}
                    <a
                      href={api.getExportUrl(tt.id)}
                      download
                      className="inline-block rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
                    >
                      Export
                    </a>
                  </td>
                </tr>
              ))}
              {timetablesList.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-slate-500">
                    No versions saved yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
