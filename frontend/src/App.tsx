import { useCallback, useEffect, useState } from 'react';
import { Eye, EyeOff } from 'lucide-react';
import { Sidebar } from './layouts/Sidebar';
import { OverviewPage } from './pages/OverviewPage';
import { WorkspacePage } from './pages/WorkspacePage';
import { TimetablesPage } from './pages/TimetablesPage';
import { DataManagementPage } from './pages/DataManagementPage';
import { ConstraintsPage } from './pages/ConstraintsPage';
import { SettingsPage } from './pages/SettingsPage';
import { WorkloadPage } from './pages/WorkloadPage';
import { MeetingsPage } from './pages/MeetingsPage';
import { PlacementPage } from './pages/PlacementPage';
import { ReconciliationPage } from './pages/ReconciliationPage';
import { UnifiedAssistantPage } from './pages/UnifiedAssistantPage';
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
  const [activePage, setActivePage] = useState<NavPage>('assistant');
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
  const [authRequired, setAuthRequired] = useState(false);
  const [authenticated, setAuthenticated] = useState(true);
  const [authTokenInput, setAuthTokenInput] = useState('');
  const [showAuthToken, setShowAuthToken] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [visitedPages, setVisitedPages] = useState<Set<NavPage>>(() => new Set(['assistant']));

  const handleLogout = async () => {
    try {
      await api.logout();
    } catch {
      // ignore network errors on logout
    }
    setAuthenticated(false);
    setAuthTokenInput('');
    setShowAuthToken(false);
    setVisitedPages(new Set(['assistant']));
    setActivePage('assistant');
    setActiveTimetable(null);
  };

  const handleSelectPage = (page: NavPage) => {
    setActivePage(page);
    setVisitedPages((prev) => {
      if (prev.has(page)) return prev;
      const next = new Set(prev);
      next.add(page);
      return next;
    });
  };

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
    (async () => {
      try {
        const st = await api.getAuthStatus();
        setAuthRequired(st.auth_required);
        setAuthenticated(st.authenticated);
        if (!st.auth_required || st.authenticated) {
          await refreshAll();
        }
      } catch {
        await refreshAll();
      }
    })();
  }, [refreshAll]);

  const handleLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    if (!authTokenInput.trim()) {
      setAuthError('Please enter an access token.');
      return;
    }
    try {
      await api.login(authTokenInput);
      setAuthenticated(true);
      setAuthTokenInput('');
      await refreshAll();
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Invalid access token');
    }
  };

  if (authRequired && !authenticated) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-slate-950 text-slate-100 p-4">
        <form
          onSubmit={handleLoginSubmit}
          className="w-full max-w-sm rounded-xl border border-slate-800 bg-slate-900 p-6 space-y-4 shadow-xl"
        >
          <div>
            <h1 className="text-base font-semibold text-slate-100">Chronos Academic</h1>
            <p className="mt-1 text-xs text-slate-400">
              Enter the deployment access token to open the scheduling workspace.
            </p>
          </div>
          {authError && (
            <div
              id="auth-token-error"
              role="alert"
              className="rounded border border-rose-800/60 bg-rose-950/40 px-3 py-2 text-xs text-rose-200"
            >
              {authError}
            </div>
          )}
          <div>
            <label htmlFor="auth-token-input" className="block text-[11px] font-medium text-slate-300 mb-1">
              Access Token
            </label>
            <div className="relative">
              <input
                id="auth-token-input"
                type={showAuthToken ? 'text' : 'password'}
                value={authTokenInput}
                onChange={(e) => {
                  setAuthTokenInput(e.target.value);
                  if (authError) setAuthError(null);
                }}
                aria-invalid={Boolean(authError)}
                aria-describedby={authError ? 'auth-token-error' : undefined}
                placeholder="Paste deployment access token"
                className="w-full rounded-md border border-slate-700 bg-slate-950 pl-3 pr-9 py-2 text-xs text-slate-100 focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setShowAuthToken((v) => !v)}
                aria-label={showAuthToken ? 'Hide access token' : 'Show access token'}
                className="absolute inset-y-0 right-0 flex items-center px-2.5 text-slate-400 hover:text-slate-200"
              >
                {showAuthToken ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>
          <button
            type="submit"
            className="w-full rounded-md bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-500 transition-colors"
          >
            Sign In
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-slate-950 text-slate-100">
      <Sidebar
        activePage={activePage}
        onSelectPage={handleSelectPage}
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((c) => !c)}
        showLogout={authRequired}
        onLogout={handleLogout}
      />

      <main className="flex-1 min-w-0 overflow-x-hidden overflow-y-auto flex flex-col">
        {loadError && (
          <div className="border-b border-rose-800/60 bg-rose-950/50 px-4 py-2 text-xs text-rose-200">
            Backend connection error: {loadError}
          </div>
        )}

        {visitedPages.has('assistant') && (
          <div className={activePage === 'assistant' ? 'flex-1 min-h-0 flex flex-col' : 'hidden'}>
            <UnifiedAssistantPage
              departments={departments}
              aiAvailable={context?.ai_available ?? false}
              onNavigate={handleSelectPage}
              onTimetableChanged={refreshAll}
            />
          </div>
        )}

        {activePage === 'overview' && (
          <OverviewPage stats={stats} onNavigate={setActivePage} />
        )}

        {visitedPages.has('workspace') && (
          <div className={activePage === 'workspace' ? 'flex-1 min-h-0 flex flex-col' : 'hidden'}>
            <WorkspacePage
              context={context}
              sections={sections}
              config={config}
              activeTimetable={activeTimetable}
              timetablesList={timetablesList}
              onTimetableUpdated={refreshAll}
            />
          </div>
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

        {visitedPages.has('placement') && (
          <div className={activePage === 'placement' ? 'flex-1 min-h-0 flex flex-col' : 'hidden'}>
            <PlacementPage aiAvailable={context?.ai_available ?? false} />
          </div>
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
