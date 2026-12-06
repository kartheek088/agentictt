import React, { useState } from 'react';
import { Plus, Search, Trash2 } from 'lucide-react';
import { api } from '../services/api';
import type {
  Department,
  Faculty,
  Room,
  Section,
  Subject,
  TeachingAssignment,
} from '../types';

interface DataManagementPageProps {
  mode: 'faculty' | 'subjects' | 'sections' | 'rooms';
  departments: Department[];
  faculty: Faculty[];
  subjects: Subject[];
  sections: Section[];
  rooms: Room[];
  teachingAssignments: TeachingAssignment[];
  onRefresh: () => Promise<void>;
}

export const DataManagementPage: React.FC<DataManagementPageProps> = ({
  mode,
  departments,
  faculty,
  subjects,
  sections,
  rooms,
  teachingAssignments,
  onRefresh,
}) => {
  const [search, setSearch] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);

  // Form states
  const defaultDeptId = departments[0]?.id ?? 1;
  const [facName, setFacName] = useState('');
  const [facMaxDay, setFacMaxDay] = useState(4);
  const [facMaxWeek, setFacMaxWeek] = useState(18);
  const [facSubjIds, setFacSubjIds] = useState<number[]>([]);

  const [subjName, setSubjName] = useState('');
  const [subjCode, setSubjCode] = useState('');
  const [subjSem, setSubjSem] = useState(5);
  const [subjType, setSubjType] = useState<'theory' | 'laboratory'>('theory');

  const [secName, setSecName] = useState('');
  const [secYear, setSecYear] = useState(3);
  const [secSem, setSecSem] = useState(5);
  const [secCount, setSecCount] = useState(60);

  const [roomName, setRoomName] = useState('');
  const [roomType, setRoomType] = useState<'classroom' | 'laboratory'>('classroom');
  const [roomCap, setRoomCap] = useState(65);

  // Teaching assignment inline form (shown in sections view)
  const [taSecId, setTaSecId] = useState<number>(sections[0]?.id ?? 0);
  const [taSubjId, setTaSubjId] = useState<number>(subjects[0]?.id ?? 0);
  const [taFacId, setTaFacId] = useState<number>(faculty[0]?.id ?? 0);
  const [taPeriods, setTaPeriods] = useState(3);
  const [taSessions, setTaSessions] = useState(3);
  const [taDuration, setTaDuration] = useState(1);

  const q = search.toLowerCase();

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      if (mode === 'faculty') {
        await api.createFaculty({
          name: facName,
          department_id: defaultDeptId,
          max_periods_per_day: facMaxDay,
          max_periods_per_week: facMaxWeek,
          eligible_subject_ids: facSubjIds,
        });
        setFacName('');
        setFacSubjIds([]);
      } else if (mode === 'subjects') {
        await api.createSubject({
          name: subjName,
          code: subjCode,
          department_id: defaultDeptId,
          semester: subjSem,
          subject_type: subjType,
        });
        setSubjName('');
        setSubjCode('');
      } else if (mode === 'sections') {
        await api.createSection({
          name: secName,
          department_id: defaultDeptId,
          academic_year: secYear,
          semester: secSem,
          student_count: secCount,
        });
        setSecName('');
      } else if (mode === 'rooms') {
        await api.createRoom({
          name: roomName,
          room_type: roomType,
          capacity: roomCap,
        });
        setRoomName('');
      }
      setShowForm(false);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Save failed');
    }
  };

  const handleCreateTA = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.createTeachingAssignment({
        section_id: taSecId || sections[0]?.id,
        subject_id: taSubjId || subjects[0]?.id,
        faculty_id: taFacId || faculty[0]?.id,
        periods_per_week: taPeriods,
        num_sessions: taSessions,
        session_duration: taDuration,
      });
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create assignment');
    }
  };

  const titles = {
    faculty: 'Faculty Directory',
    subjects: 'Subjects Catalog',
    sections: 'Sections & Teaching Assignments',
    rooms: 'Classrooms & Laboratories',
  };

  return (
    <div className="p-6 space-y-5 max-w-6xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">{titles[mode]}</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Manage academic entities stored in SQLite
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="h-3.5 w-3.5 text-slate-500 absolute left-2.5 top-2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search..."
              className="rounded-md border border-slate-700 bg-slate-900 pl-8 pr-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <button
            onClick={() => setShowForm((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
          >
            <Plus className="h-3.5 w-3.5" />
            Add {mode === 'rooms' ? 'Room' : mode.slice(0, -1)}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-rose-800/60 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
          {error}
        </div>
      )}

      {showForm && (
        <form
          onSubmit={handleCreate}
          className="rounded-lg border border-slate-800 bg-slate-900/70 p-4 space-y-3 text-xs"
        >
          {mode === 'faculty' && (
            <div className="grid sm:grid-cols-3 gap-3">
              <input
                required
                placeholder="Faculty Name"
                value={facName}
                onChange={(e) => setFacName(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <input
                type="number"
                min={1}
                max={8}
                value={facMaxDay}
                onChange={(e) => setFacMaxDay(Number(e.target.value))}
                placeholder="Max/Day"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <input
                type="number"
                min={1}
                max={35}
                value={facMaxWeek}
                onChange={(e) => setFacMaxWeek(Number(e.target.value))}
                placeholder="Max/Week"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <div className="sm:col-span-3 flex flex-wrap gap-2">
                {subjects.map((s) => (
                  <label key={s.id} className="inline-flex items-center gap-1 text-slate-300">
                    <input
                      type="checkbox"
                      checked={facSubjIds.includes(s.id)}
                      onChange={(e) =>
                        setFacSubjIds((prev) =>
                          e.target.checked ? [...prev, s.id] : prev.filter((id) => id !== s.id)
                        )
                      }
                    />
                    {s.code}
                  </label>
                ))}
              </div>
            </div>
          )}

          {mode === 'subjects' && (
            <div className="grid sm:grid-cols-4 gap-3">
              <input
                required
                placeholder="Subject Code (e.g. CS510)"
                value={subjCode}
                onChange={(e) => setSubjCode(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <input
                required
                placeholder="Subject Name"
                value={subjName}
                onChange={(e) => setSubjName(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <input
                type="number"
                min={1}
                max={8}
                value={subjSem}
                onChange={(e) => setSubjSem(Number(e.target.value))}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <select
                value={subjType}
                onChange={(e) => setSubjType(e.target.value as 'theory' | 'laboratory')}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              >
                <option value="theory">Theory</option>
                <option value="laboratory">Laboratory</option>
              </select>
            </div>
          )}

          {mode === 'sections' && (
            <div className="grid sm:grid-cols-4 gap-3">
              <input
                required
                placeholder="Section Name (e.g. CSE-3E)"
                value={secName}
                onChange={(e) => setSecName(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <input
                type="number"
                min={1}
                max={5}
                value={secYear}
                onChange={(e) => setSecYear(Number(e.target.value))}
                placeholder="Year"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <input
                type="number"
                min={1}
                max={10}
                value={secSem}
                onChange={(e) => setSecSem(Number(e.target.value))}
                placeholder="Semester"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <input
                type="number"
                min={1}
                max={200}
                value={secCount}
                onChange={(e) => setSecCount(Number(e.target.value))}
                placeholder="Students"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
          )}

          {mode === 'rooms' && (
            <div className="grid sm:grid-cols-3 gap-3">
              <input
                required
                placeholder="Room Name (e.g. CR-105)"
                value={roomName}
                onChange={(e) => setRoomName(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
              <select
                value={roomType}
                onChange={(e) => setRoomType(e.target.value as 'classroom' | 'laboratory')}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              >
                <option value="classroom">Classroom</option>
                <option value="laboratory">Laboratory</option>
              </select>
              <input
                type="number"
                min={1}
                max={300}
                value={roomCap}
                onChange={(e) => setRoomCap(Number(e.target.value))}
                placeholder="Capacity"
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
          )}

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="rounded border border-slate-700 px-3 py-1.5 text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded bg-indigo-600 px-3 py-1.5 text-white hover:bg-indigo-500"
            >
              Save
            </button>
          </div>
        </form>
      )}

      {/* Main Table */}
      <div className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-x-auto">
        {mode === 'faculty' && (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-2">Name</th>
                <th className="px-4 py-2">Eligible Subjects</th>
                <th className="px-4 py-2">Max/Day</th>
                <th className="px-4 py-2">Max/Week</th>
                <th className="px-4 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {faculty
                .filter((f) => f.name.toLowerCase().includes(q))
                .map((f) => (
                  <tr key={f.id} className="hover:bg-slate-900/40">
                    <td className="px-4 py-2.5 font-medium text-slate-200">{f.name}</td>
                    <td className="px-4 py-2.5 text-slate-300">
                      {f.eligible_subject_codes.join(', ') || '—'}
                    </td>
                    <td className="px-4 py-2.5 text-slate-300">{f.max_periods_per_day}</td>
                    <td className="px-4 py-2.5 text-slate-300">{f.max_periods_per_week}</td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        onClick={async () => {
                          await api.deleteFaculty(f.id);
                          await onRefresh();
                        }}
                        className="text-slate-400 hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5 inline" />
                      </button>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        )}

        {mode === 'subjects' && (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-2">Code</th>
                <th className="px-4 py-2">Name</th>
                <th className="px-4 py-2">Type</th>
                <th className="px-4 py-2">Semester</th>
                <th className="px-4 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {subjects
                .filter((s) => s.name.toLowerCase().includes(q) || s.code.toLowerCase().includes(q))
                .map((s) => (
                  <tr key={s.id} className="hover:bg-slate-900/40">
                    <td className="px-4 py-2.5 font-mono text-slate-200">{s.code}</td>
                    <td className="px-4 py-2.5 text-slate-200">{s.name}</td>
                    <td className="px-4 py-2.5 capitalize text-slate-300">{s.subject_type}</td>
                    <td className="px-4 py-2.5 text-slate-300">{s.semester}</td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        onClick={async () => {
                          await api.deleteSubject(s.id);
                          await onRefresh();
                        }}
                        className="text-slate-400 hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5 inline" />
                      </button>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        )}

        {mode === 'sections' && (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-2">Section</th>
                <th className="px-4 py-2">Year</th>
                <th className="px-4 py-2">Semester</th>
                <th className="px-4 py-2">Students</th>
                <th className="px-4 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {sections
                .filter((s) => s.name.toLowerCase().includes(q))
                .map((s) => (
                  <tr key={s.id} className="hover:bg-slate-900/40">
                    <td className="px-4 py-2.5 font-medium text-slate-200">{s.name}</td>
                    <td className="px-4 py-2.5 text-slate-300">{s.academic_year}</td>
                    <td className="px-4 py-2.5 text-slate-300">{s.semester}</td>
                    <td className="px-4 py-2.5 text-slate-300">{s.student_count}</td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        onClick={async () => {
                          await api.deleteSection(s.id);
                          await onRefresh();
                        }}
                        className="text-slate-400 hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5 inline" />
                      </button>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        )}

        {mode === 'rooms' && (
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-4 py-2">Room</th>
                <th className="px-4 py-2">Type</th>
                <th className="px-4 py-2">Capacity</th>
                <th className="px-4 py-2">Compatible Labs</th>
                <th className="px-4 py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {rooms
                .filter((r) => r.name.toLowerCase().includes(q))
                .map((r) => (
                  <tr key={r.id} className="hover:bg-slate-900/40">
                    <td className="px-4 py-2.5 font-medium text-slate-200">{r.name}</td>
                    <td className="px-4 py-2.5 capitalize text-slate-300">{r.room_type}</td>
                    <td className="px-4 py-2.5 text-slate-300">{r.capacity}</td>
                    <td className="px-4 py-2.5 text-slate-400">
                      {r.compatible_subject_codes.join(', ') || 'All Theory'}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        onClick={async () => {
                          await api.deleteRoom(r.id);
                          await onRefresh();
                        }}
                        className="text-slate-400 hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5 inline" />
                      </button>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Teaching Assignments section when viewing Sections */}
      {mode === 'sections' && (
        <div className="space-y-3 pt-2">
          <h2 className="text-sm font-semibold text-slate-200">
            Teaching Assignments ({teachingAssignments.length})
          </h2>
          <form
            onSubmit={handleCreateTA}
            className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/50 p-3 text-xs"
          >
            <select
              value={taSecId || sections[0]?.id || ''}
              onChange={(e) => setTaSecId(Number(e.target.value))}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
            >
              {sections.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            <select
              value={taSubjId || subjects[0]?.id || ''}
              onChange={(e) => setTaSubjId(Number(e.target.value))}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
            >
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} - {s.name}
                </option>
              ))}
            </select>
            <select
              value={taFacId || faculty[0]?.id || ''}
              onChange={(e) => setTaFacId(Number(e.target.value))}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
            >
              {faculty.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
            <input
              type="number"
              min={1}
              max={10}
              value={taPeriods}
              onChange={(e) => setTaPeriods(Number(e.target.value))}
              title="Periods/Week"
              className="w-16 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
            />
            <input
              type="number"
              min={1}
              max={10}
              value={taSessions}
              onChange={(e) => setTaSessions(Number(e.target.value))}
              title="Sessions"
              className="w-16 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
            />
            <input
              type="number"
              min={1}
              max={4}
              value={taDuration}
              onChange={(e) => setTaDuration(Number(e.target.value))}
              title="Duration"
              className="w-16 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200"
            />
            <button
              type="submit"
              className="rounded bg-indigo-600 px-3 py-1 text-white hover:bg-indigo-500"
            >
              Assign
            </button>
          </form>

          <div className="rounded-lg border border-slate-800 bg-slate-900/60 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-900 text-slate-400">
                <tr>
                  <th className="px-4 py-2">Section</th>
                  <th className="px-4 py-2">Subject</th>
                  <th className="px-4 py-2">Faculty</th>
                  <th className="px-4 py-2">Periods/Wk</th>
                  <th className="px-4 py-2">Sessions × Dur</th>
                  <th className="px-4 py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {teachingAssignments.map((ta) => (
                  <tr key={ta.id} className="hover:bg-slate-900/40">
                    <td className="px-4 py-2 font-medium text-slate-200">{ta.section_name}</td>
                    <td className="px-4 py-2 text-slate-300">
                      {ta.subject_code} ({ta.subject_type})
                    </td>
                    <td className="px-4 py-2 text-slate-300">{ta.faculty_name}</td>
                    <td className="px-4 py-2 text-slate-300">{ta.periods_per_week}</td>
                    <td className="px-4 py-2 text-slate-400">
                      {ta.num_sessions} × {ta.session_duration}
                    </td>
                    <td className="px-4 py-2 text-right">
                      <button
                        onClick={async () => {
                          await api.deleteTeachingAssignment(ta.id);
                          await onRefresh();
                        }}
                        className="text-slate-400 hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5 inline" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
