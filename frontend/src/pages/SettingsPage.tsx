import React, { useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { api } from '../services/api';
import type { AcademicConfig } from '../types';

interface SettingsPageProps {
  config: AcademicConfig | null;
  onRefresh: () => Promise<void>;
}

const ALL_DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

export const SettingsPage: React.FC<SettingsPageProps> = ({ config, onRefresh }) => {
  const [workingDays, setWorkingDays] = useState<string[]>([]);
  const [periodsPerDay, setPeriodsPerDay] = useState(7);
  const [lunchAfter, setLunchAfter] = useState(4);
  const [lunchStart, setLunchStart] = useState('12:30');
  const [lunchEnd, setLunchEnd] = useState('13:15');
  const [maxDay, setMaxDay] = useState(4);
  const [maxWeek, setMaxWeek] = useState(18);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (config) {
      setWorkingDays(config.working_days);
      setPeriodsPerDay(config.periods_per_day);
      setLunchAfter(config.lunch_after_period);
      setLunchStart(config.lunch_start);
      setLunchEnd(config.lunch_end);
      setMaxDay(config.default_max_periods_per_day);
      setMaxWeek(config.default_max_periods_per_week);
    }
  }, [config]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setMessage(null);
    setError(null);
    try {
      await api.updateSettings({
        working_days: workingDays,
        periods_per_day: periodsPerDay,
        lunch_after_period: lunchAfter,
        lunch_start: lunchStart,
        lunch_end: lunchEnd,
        default_max_periods_per_day: maxDay,
        default_max_periods_per_week: maxWeek,
      });
      await onRefresh();
      setMessage('Academic configuration saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update settings');
    }
  };

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-5">
      <div>
        <h1 className="text-lg font-semibold text-slate-100">Academic Settings</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Configure working days, period structure, lunch break, and workload defaults
        </p>
      </div>

      {message && (
        <div className="rounded-md border border-emerald-800/60 bg-emerald-950/40 px-3 py-2 text-xs text-emerald-200">
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-md border border-rose-800/60 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}

      <form
        onSubmit={handleSave}
        className="rounded-lg border border-slate-800 bg-slate-900/60 p-5 space-y-4 text-xs"
      >
        <div>
          <label className="block font-medium text-slate-300 mb-2">Working Days</label>
          <div className="flex flex-wrap gap-3">
            {ALL_DAYS.map((day) => (
              <label key={day} className="inline-flex items-center gap-1.5 text-slate-300">
                <input
                  type="checkbox"
                  checked={workingDays.includes(day)}
                  onChange={(e) =>
                    setWorkingDays((prev) =>
                      e.target.checked ? [...prev, day] : prev.filter((d) => d !== day)
                    )
                  }
                />
                {day}
              </label>
            ))}
          </div>
        </div>

        <div className="grid sm:grid-cols-2 gap-4">
          <div>
            <label className="block font-medium text-slate-300 mb-1">Periods per Day</label>
            <input
              type="number"
              min={4}
              max={10}
              value={periodsPerDay}
              onChange={(e) => setPeriodsPerDay(Number(e.target.value))}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-300 mb-1">Lunch After Period</label>
            <input
              type="number"
              min={1}
              max={9}
              value={lunchAfter}
              onChange={(e) => setLunchAfter(Number(e.target.value))}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-300 mb-1">Lunch Start</label>
            <input
              type="text"
              value={lunchStart}
              onChange={(e) => setLunchStart(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-300 mb-1">Lunch End</label>
            <input
              type="text"
              value={lunchEnd}
              onChange={(e) => setLunchEnd(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-300 mb-1">
              Default Max Periods / Day
            </label>
            <input
              type="number"
              min={1}
              max={10}
              value={maxDay}
              onChange={(e) => setMaxDay(Number(e.target.value))}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-300 mb-1">
              Default Max Periods / Week
            </label>
            <input
              type="number"
              min={1}
              max={45}
              value={maxWeek}
              onChange={(e) => setMaxWeek(Number(e.target.value))}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
            />
          </div>
        </div>

        <div className="pt-2 flex justify-end">
          <button
            type="submit"
            className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-3.5 py-2 font-medium text-white hover:bg-indigo-500"
          >
            <Save className="h-3.5 w-3.5" />
            Save Configuration
          </button>
        </div>
      </form>
    </div>
  );
};
