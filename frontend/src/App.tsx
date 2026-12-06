import { useCallback, useEffect, useState } from 'react';
import { Sidebar } from './layouts/Sidebar';
import { OverviewPage } from './pages/OverviewPage';
import { WorkspacePage } from './pages/WorkspacePage';
import { TimetablesPage } from './pages/TimetablesPage';
import { DataManagementPage } from './pages/DataManagementPage';
import { ConstraintsPage } from './pages/ConstraintsPage';
import { SettingsPage } from './pages/SettingsPage';
import { WorkloadPage } from './pages/WorkloadPage';
import { MeetingsPage } from './pages/MeetingsPage';
import { ReconciliationPage } from './pages/ReconciliationPage';
import { api } from './services/api';
import type {
  AcademicConfig,
  AppContextData,
  CustomConstraint,
  DashboardStats,
  Department,
  Faculty,
  NavPage,
  Room,
  Section,
  Subject,
  TeachingAssignment,
  Timetable,
  TimetableSummary,
} from './types';

export function App() {
  const [activePage, setActivePage] = useState<NavPage>('workspace');
  const [collapsed, setCollapsed] = useState(false);

  const [context, setContext] = useState<AppContextData | null>(null);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [faculty, setFaculty] = useState<Faculty[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [sections, setSections] = useState<Section[]>([]);
  const [rooms, setRooms] = useState<Room[]>([]);
  const [teachingAssignments, setTeachingAssignments] = useState<TeachingAssignment[]>([]);
  const [constraints, setConstraints] = useState<CustomConstraint[]>([]);
  const [config, setConfig] = useState<AcademicConfig | null>(null);
  const [timetablesList, setTimetablesList] = useState<TimetableSummary[]>([]);
  const [activeTimetable, setActiveTimetable] = useState<Timetable | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const refreshAll = useCallback(async (preferredTimetableId?: number) => {
    try {
      const [
        ctx,
        dash,
        depts,
        fac,
        subj,
        secs,
        rms,
        tas,
        cons,
        cfg,
        ttList,
      ] = await Promise.all([
        api.getContext(),
        api.getDashboard(),
        api.getDepartments(),
        api.listFaculty(),
        api.listSubjects(),
        api.listSections(),
        api.listRooms(),
        api.listTeachingAssignments(),
        api.listConstraints(),
        api.getSettings(),
        api.listTimetables(),
      ]);

      setContext(ctx);
      setStats(dash);
      setDepartments(depts);
      setFaculty(fac);
      setSubjects(subj);
      setSections(secs);
      setRooms(rms);
      setTeachingAssignments(tas);
      setConstraints(cons);
      setConfig(cfg);
      setTimetablesList(ttList);

      const ttIdToLoad =
        preferredTimetableId ?? ctx.active_timetable_id ?? ttList.find((t) => t.is_active)?.id;
      if (ttIdToLoad) {
        const tt = await api.getTimetable(ttIdToLoad);
        setActiveTimetable(tt);
      } else {
        setActiveTimetable(null);
      }
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : 'Failed to connect to backend API');
    }
  }, []);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-slate-950 text-slate-100">
      <Sidebar
        activePage={activePage}
        onSelectPage={setActivePage}
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((c) => !c)}
      />

      <main className="flex-1 overflow-y-auto flex flex-col">
        {loadError && (
          <div className="border-b border-rose-800/60 bg-rose-950/50 px-4 py-2 text-xs text-rose-200">
            Backend connection error: {loadError}
          </div>
        )}

        {activePage === 'overview' && (
          <OverviewPage stats={stats} onNavigate={setActivePage} />
        )}

        {activePage === 'workspace' && (
          <WorkspacePage
            context={context}
            sections={sections}
            config={config}
            activeTimetable={activeTimetable}
            timetablesList={timetablesList}
            onTimetableUpdated={refreshAll}
          />
        )}

        {activePage === 'timetables' && (
          <TimetablesPage
            activeTimetable={activeTimetable}
            timetablesList={timetablesList}
            sections={sections}
            faculty={faculty}
            rooms={rooms}
            config={config}
            onRefresh={refreshAll}
          />
        )}

        {(activePage === 'faculty' ||
          activePage === 'subjects' ||
          activePage === 'sections' ||
          activePage === 'rooms') && (
          <DataManagementPage
            mode={activePage}
            departments={departments}
            faculty={faculty}
            subjects={subjects}
            sections={sections}
            rooms={rooms}
            teachingAssignments={teachingAssignments}
            onRefresh={() => refreshAll()}
          />
        )}

        {activePage === 'workload' && <WorkloadPage />}

        {activePage === 'meetings' && (
          <MeetingsPage faculty={faculty} rooms={rooms} onRefresh={refreshAll} />
        )}

        {activePage === 'reconciliation' && <ReconciliationPage />}

        {activePage === 'constraints' && (
          <ConstraintsPage constraints={constraints} onRefresh={() => refreshAll()} />
        )}

        {activePage === 'settings' && (
          <SettingsPage config={config} onRefresh={() => refreshAll()} />
        )}
      </main>
    </div>
  );
}

export default App;
