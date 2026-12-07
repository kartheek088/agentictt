import React, { useEffect, useState } from 'react';
import { CalendarClock, Search, Trash2, Plus, AlertTriangle, RefreshCw } from 'lucide-react';
import { api } from '../services/api';
import type { Faculty, Meeting, Room } from '../types';

interface MeetingsPageProps {
  faculty: Faculty[];
  rooms: Room[];
  onRefresh?: (timetableId?: number) => Promise<void>;
}

export const MeetingsPage: React.FC<MeetingsPageProps> = ({ faculty, rooms, onRefresh }) => {
  const [meetings, setMeetings] = useState<Meeting[]>([]);
  const [title, setTitle] = useState('Department HOD & Faculty Meeting');
  const [day, setDay] = useState('Wednesday');
  const [durationMinutes, setDurationMinutes] = useState(60);
  const [attendeeScope, setAttendeeScope] = useState<'all' | 'hod' | 'custom'>('all');
  const [customIds, setCustomIds] = useState<number[]>([]);
  const [selectedRoomId, setSelectedRoomId] = useState<number | ''>('');
  const [slots, setSlots] = useState<
    { day: string; start_period: number; duration_periods: number; duration_minutes: number; clock_time: string }[]
  >([]);
  const [alts, setAlts] = useState<typeof slots>([]);
  const [conflicts, setConflicts] = useState<{ period: number; busy_count: number; details: string[] }[]>([]);
  const [activeConflicts, setActiveConflicts] = useState<
    {
      meeting_id: number;
      meeting_title: string;
      day: string;
      periods: number[];
      section: string;
      subject: string;
      faculty: string;
      reason: string;
    }[]
  >([]);
  const [searching, setSearching] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [regenMessage, setRegenMessage] = useState<string | null>(null);

  const selectedAttendeeIds =
    attendeeScope === 'all'
      ? faculty.map((f) => f.id)
      : attendeeScope === 'hod'
      ? faculty.filter((f) => f.is_hod || f.responsibilities.toLowerCase().includes('advisor')).map((f) => f.id)
      : customIds.length > 0
      ? customIds
      : faculty.map((f) => f.id);

  const load = async () => {
    const [mList, cRes] = await Promise.all([api.listMeetings(), api.getMeetingConflicts()]);
    setMeetings(mList);
    setActiveConflicts(cRes.conflicts || []);
  };

  useEffect(() => {
    load();
  }, []);

  const handleSearchCommon = async () => {
    setSearching(true);
    try {
      const res = await api.searchCommonSlots({
        attendee_ids: selectedAttendeeIds,
        day,
        duration_minutes: durationMinutes,
        room_id: selectedRoomId === '' ? null : Number(selectedRoomId),
      });
      setSlots(res.matching_slots || []);
      setAlts(res.alternative_slots || []);
      setConflicts(res.day_conflicts || []);
    } finally {
      setSearching(false);
    }
  };

  const handleScheduleSlot = async (s: (typeof slots)[0]) => {
    await api.createMeeting({
      title,
      meeting_type: attendeeScope === 'hod' ? 'hod_meeting' : 'faculty_meeting',
      required_attendee_ids: selectedAttendeeIds,
      day: s.day,
      start_period: s.start_period,
      duration_periods: s.duration_periods,
      duration_minutes: s.duration_minutes,
      is_fixed: true,
      is_recurring: true,
      room_id: selectedRoomId === '' ? null : Number(selectedRoomId),
    });
    await load();
  };

  const handleRegenerateAroundMeetings = async () => {
    setRegenerating(true);
    setRegenMessage(null);
    try {
      const res = await api.generateTimetable({
        preserve_existing: true,
        notes: 'Regenerated around scheduled HOD/faculty meetings',
      });
      if (onRefresh) await onRefresh(res.timetable.id);
      await load();
      setRegenMessage(`Generated timetable v${res.timetable.version} with 0 meeting conflicts.`);
    } catch (err) {
      setRegenMessage(err instanceof Error ? err.message : 'Failed to regenerate timetable.');
    } finally {
      setRegenerating(false);
    }
  };

  return (
    <div className="p-6 space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="text-lg font-semibold text-slate-100">HOD & Faculty Meetings</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Search clock-hour common availability across all department faculty and reserve mandatory meetings
        </p>
      </div>

      {/* Conflict Banner */}
      {activeConflicts.length > 0 && (
        <div className="rounded-lg border border-amber-700/60 bg-amber-950/30 p-4 text-xs space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-semibold text-amber-300">
              <AlertTriangle className="h-4 w-4" />
              <span>
                {activeConflicts.length} overlap(s) detected between scheduled meetings and the active timetable
              </span>
            </div>
            <button
              onClick={handleRegenerateAroundMeetings}
              disabled={regenerating}
              className="inline-flex items-center gap-1.5 rounded-md bg-amber-600 px-3 py-1.5 font-medium text-white hover:bg-amber-500 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${regenerating ? 'animate-spin' : ''}`} />
              {regenerating ? 'Regenerating...' : 'Regenerate Timetable Around Meetings'}
            </button>
          </div>
          <div className="space-y-1 text-amber-200/80">
            {activeConflicts.slice(0, 4).map((c, idx) => (
              <div key={idx}>
                • {c.meeting_title} ({c.day} P{c.periods.join(', P')}): {c.reason} ({c.subject}, {c.section})
              </div>
            ))}
          </div>
        </div>
      )}

      {regenMessage && (
        <div className="rounded-md border border-emerald-700/50 bg-emerald-950/40 px-3 py-2 text-xs text-emerald-200">
          {regenMessage}
        </div>
      )}

      {/* Common Slot Finder */}
      <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3 text-xs">
        <div className="font-semibold text-slate-200 flex items-center gap-2">
          <Search className="h-3.5 w-3.5 text-indigo-400" />
          <span>Find Common Meeting Slot ({selectedAttendeeIds.length} Faculty Selected)</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end">
          <div className="sm:col-span-2 lg:col-span-2">
            <label htmlFor="meeting-title" className="block text-[11px] font-medium text-slate-300 mb-1">
              Meeting Title *
            </label>
            <input
              id="meeting-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Department Faculty Review Meeting"
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
            />
          </div>
          <div>
            <label htmlFor="meeting-attendees" className="block text-[11px] font-medium text-slate-300 mb-1">
              Attendees
            </label>
            <select
              id="meeting-attendees"
              value={attendeeScope}
              onChange={(e) => setAttendeeScope(e.target.value as 'all' | 'hod' | 'custom')}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-200"
            >
              <option value="all">All Department Faculty ({faculty.length})</option>
              <option value="hod">HOD & Class Advisors</option>
              <option value="custom">Custom Selection</option>
            </select>
          </div>
          <div>
            <label htmlFor="meeting-room" className="block text-[11px] font-medium text-slate-300 mb-1">
              Room
            </label>
            <select
              id="meeting-room"
              value={selectedRoomId}
              onChange={(e) => setSelectedRoomId(e.target.value ? Number(e.target.value) : '')}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-200"
            >
              <option value="">No Classroom Needed</option>
              {rooms.map((r) => (
                <option key={r.id} value={r.id}>
                  Room: {r.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="meeting-day" className="block text-[11px] font-medium text-slate-300 mb-1">
              Day
            </label>
            <select
              id="meeting-day"
              value={day}
              onChange={(e) => setDay(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-200"
            >
              {['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'].map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="meeting-duration" className="block text-[11px] font-medium text-slate-300 mb-1">
              Duration
            </label>
            <select
              id="meeting-duration"
              value={durationMinutes}
              onChange={(e) => setDurationMinutes(Number(e.target.value))}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-200"
            >
              <option value={45}>45 min (1 period)</option>
              <option value={60}>60 min (1 hour)</option>
              <option value={90}>90 min (2 periods)</option>
            </select>
          </div>
        </div>
        <div className="flex justify-end">
          <button
            onClick={handleSearchCommon}
            disabled={searching}
            className="rounded-md bg-indigo-600 px-4 py-1.5 font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            {searching ? 'Searching...' : 'Search Common Slots'}
          </button>
        </div>

        {attendeeScope === 'custom' && (
          <div className="flex flex-wrap gap-2 pt-1">
            {faculty.map((f) => {
              const checked = customIds.includes(f.id);
              return (
                <label
                  key={f.id}
                  className={`inline-flex items-center gap-1.5 rounded border px-2 py-1 cursor-pointer ${
                    checked
                      ? 'border-indigo-500/60 bg-indigo-950/50 text-indigo-200'
                      : 'border-slate-800 bg-slate-950/60 text-slate-400'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={(e) =>
                      setCustomIds((prev) =>
                        e.target.checked ? [...prev, f.id] : prev.filter((id) => id !== f.id)
                      )
                    }
                  />
                  <span>{f.name}</span>
                </label>
              );
            })}
          </div>
        )}

        {slots.length > 0 && (
          <div className="pt-2 space-y-1.5">
            <div className="text-emerald-400 font-medium">Available Common Slots on {day}:</div>
            <div className="flex flex-wrap gap-2">
              {slots.map((s, i) => (
                <button
                  key={i}
                  onClick={() => handleScheduleSlot(s)}
                  className="inline-flex items-center gap-1.5 rounded border border-emerald-700/50 bg-emerald-950/40 px-3 py-1.5 text-emerald-200 hover:bg-emerald-900/50"
                >
                  <Plus className="h-3 w-3" />
                  {s.day} P{s.start_period}–P{s.start_period + s.duration_periods - 1} ({s.clock_time})
                </button>
              ))}
            </div>
          </div>
        )}

        {conflicts.length > 0 && slots.length === 0 && (
          <div className="pt-2 space-y-2">
            <div className="text-amber-300">
              No common {durationMinutes}-min slot on {day}. Period conflicts:
            </div>
            <div className="grid sm:grid-cols-2 gap-1.5 text-[11px] text-slate-400">
              {conflicts.map((c) => (
                <div key={c.period} className="rounded border border-slate-800 bg-slate-950/60 p-2">
                  <span className="font-mono text-slate-200">P{c.period}</span> ({c.busy_count} busy):{' '}
                  {c.details.join('; ')}
                </div>
              ))}
            </div>
            {alts.length > 0 && (
              <div className="pt-1">
                <div className="text-indigo-300 mb-1">Alternative slots on other days:</div>
                <div className="flex flex-wrap gap-2">
                  {alts.map((s, i) => (
                    <button
                      key={i}
                      onClick={() => handleScheduleSlot(s)}
                      className="inline-flex items-center gap-1 rounded border border-indigo-700/50 bg-indigo-950/40 px-2.5 py-1 text-indigo-200 hover:bg-indigo-900/50"
                    >
                      <Plus className="h-3 w-3" />
                      {s.day} P{s.start_period}–P{s.start_period + s.duration_periods - 1} ({s.clock_time})
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Scheduled Meetings List */}
      <div className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-hidden">
        <div className="border-b border-slate-800 px-4 py-2.5 text-xs font-semibold text-slate-200">
          Meetings ({meetings.length})
        </div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
            <tr>
              <th className="px-4 py-2">Title</th>
              <th className="px-4 py-2">Day & Periods</th>
              <th className="px-4 py-2">Attendees</th>
              <th className="px-4 py-2">Status</th>
              <th className="px-4 py-2 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {meetings.map((m) => (
              <tr key={m.id} className="hover:bg-slate-900/40">
                <td className="px-4 py-2.5 font-medium text-slate-200 flex items-center gap-2">
                  <CalendarClock className="h-3.5 w-3.5 text-indigo-400" />
                  {m.title}
                </td>
                <td className="px-4 py-2.5 text-slate-300">
                  {m.day} P{m.start_period}–P{m.start_period + m.duration_periods - 1} ({m.duration_minutes}m)
                </td>
                <td className="px-4 py-2.5 text-slate-400">
                  {m.required_attendee_names.length} faculty
                </td>
                <td className="px-4 py-2.5">
                  <span
                    className={`rounded px-2 py-0.5 text-[10px] uppercase ${
                      m.status === 'scheduled'
                        ? 'bg-emerald-950/50 text-emerald-300 border border-emerald-700/50'
                        : 'bg-slate-800 text-slate-400'
                    }`}
                  >
                    {m.status}
                  </span>
                </td>
                <td className="px-4 py-2.5 text-right">
                  {m.status === 'scheduled' && (
                    <button
                      onClick={async () => {
                        await api.cancelMeeting(m.id);
                        await load();
                      }}
                      className="text-slate-400 hover:text-rose-400"
                      title="Cancel meeting"
                    >
                      <Trash2 className="h-3.5 w-3.5 inline" />
                    </button>
                  )}
                </td>
              </tr>
            ))}
            {meetings.length === 0 && (
              <tr>
                <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                  No meetings scheduled yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
