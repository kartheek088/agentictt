import type {
  AcademicConfig,
  Allocation,
  AppContextData,
  ChatResponse,
  CompanyRequirementItem,
  CustomConstraint,
  DashboardStats,
  DataDiscrepancy,
  Department,
  Faculty,
  FacultyWorkloadItem,
  Meeting,
  OrchestratorAgentInfo,
  OrchestratorChatResponse,
  OrchestratorMode,
  PlacementChatResponse,
  PlacementConflictItem,
  PlacementDataset,
  PlacementOfferItem,
  PlacementOverview,
  PlacementPolicyItem,
  PlacementReportItem,
  PlacementStudent,
  Room,
  Section,
  Subject,
  TeachingAssignment,
  Timetable,
  TimetableSummary,
  ValidationReport,
} from '../types';

const API_BASE = '/api';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const errData = await res.json();
      if (typeof errData.detail === 'string') {
        message = errData.detail;
      } else if (errData.detail?.message) {
        const conflicts = errData.detail.conflicts?.join('; ') || '';
        message = conflicts ? `${errData.detail.message}: ${conflicts}` : errData.detail.message;
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(message);
  }
  return res.json();
}

export const api = {
  getAuthStatus: () => request<{ auth_required: boolean; authenticated: boolean }>('/auth/status'),
  login: (token: string) =>
    request<{ authenticated: boolean; auth_required: boolean }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ token }),
    }),
  logout: () =>
    request<{ authenticated: boolean }>('/auth/logout', {
      method: 'POST',
    }),
  getContext: () => request<AppContextData>('/context'),
  updateContext: (data: { active_department_id?: number; active_section_ids?: number[] }) =>
    request<AppContextData>('/context', { method: 'PUT', body: JSON.stringify(data) }),
  getDashboard: () => request<DashboardStats>('/dashboard'),
  getDepartments: () => request<Department[]>('/departments'),

  // Faculty
  listFaculty: () => request<Faculty[]>('/faculty'),
  createFaculty: (data: Partial<Faculty>) =>
    request<Faculty>('/faculty', { method: 'POST', body: JSON.stringify(data) }),
  updateFaculty: (id: number, data: Partial<Faculty>) =>
    request<Faculty>(`/faculty/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteFaculty: (id: number) =>
    request<{ deleted: boolean }>(`/faculty/${id}`, { method: 'DELETE' }),

  // Subjects
  listSubjects: () => request<Subject[]>('/subjects'),
  createSubject: (data: Partial<Subject>) =>
    request<Subject>('/subjects', { method: 'POST', body: JSON.stringify(data) }),
  updateSubject: (id: number, data: Partial<Subject>) =>
    request<Subject>(`/subjects/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteSubject: (id: number) =>
    request<{ deleted: boolean }>(`/subjects/${id}`, { method: 'DELETE' }),

  // Sections
  listSections: () => request<Section[]>('/sections'),
  createSection: (data: Partial<Section>) =>
    request<Section>('/sections', { method: 'POST', body: JSON.stringify(data) }),
  updateSection: (id: number, data: Partial<Section>) =>
    request<Section>(`/sections/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteSection: (id: number) =>
    request<{ deleted: boolean }>(`/sections/${id}`, { method: 'DELETE' }),

  // Rooms
  listRooms: () => request<Room[]>('/rooms'),
  createRoom: (data: Partial<Room>) =>
    request<Room>('/rooms', { method: 'POST', body: JSON.stringify(data) }),
  updateRoom: (id: number, data: Partial<Room>) =>
    request<Room>(`/rooms/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteRoom: (id: number) =>
    request<{ deleted: boolean }>(`/rooms/${id}`, { method: 'DELETE' }),

  // Teaching Assignments
  listTeachingAssignments: () => request<TeachingAssignment[]>('/teaching-assignments'),
  createTeachingAssignment: (data: Partial<TeachingAssignment>) =>
    request<TeachingAssignment>('/teaching-assignments', { method: 'POST', body: JSON.stringify(data) }),
  deleteTeachingAssignment: (id: number) =>
    request<{ deleted: boolean }>(`/teaching-assignments/${id}`, { method: 'DELETE' }),

  // Constraints
  listConstraints: () => request<CustomConstraint[]>('/constraints'),
  createConstraint: (data: Partial<CustomConstraint>) =>
    request<CustomConstraint>('/constraints', { method: 'POST', body: JSON.stringify(data) }),
  updateConstraint: (id: number, data: Partial<CustomConstraint>) =>
    request<CustomConstraint>(`/constraints/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteConstraint: (id: number) =>
    request<{ deleted: boolean }>(`/constraints/${id}`, { method: 'DELETE' }),

  // Timetables
  listTimetables: () => request<TimetableSummary[]>('/timetables'),
  getTimetable: (id: number) => request<Timetable>(`/timetables/${id}`),
  generateTimetable: (data: {
    section_ids?: number[];
    preserve_existing?: boolean;
    preserve_placement?: boolean;
    optimization_profile?: string;
    generation_mode?: string;
    notes?: string;
  }) =>
    request<{ success: boolean; timetable: Timetable }>('/timetables/generate', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  activateTimetable: (id: number) =>
    request<Timetable>(`/timetables/${id}/activate`, { method: 'POST' }),
  validateTimetable: (id: number) =>
    request<ValidationReport>(`/timetables/${id}/validate`, { method: 'POST' }),
  getExportUrl: (id: number, sectionId?: number | null) =>
    sectionId ? `${API_BASE}/timetables/${id}/export?section_id=${sectionId}` : `${API_BASE}/timetables/${id}/export`,

  // Settings
  getSettings: () => request<AcademicConfig>('/settings'),
  updateSettings: (data: Partial<AcademicConfig>) =>
    request<AcademicConfig>('/settings', { method: 'PUT', body: JSON.stringify(data) }),

  // Workload, Meetings, Discrepancies
  getFacultyWorkload: (timetableId?: number) =>
    request<FacultyWorkloadItem[]>(
      timetableId ? `/faculty/workload?timetable_id=${timetableId}` : '/faculty/workload'
    ),
  listDiscrepancies: () => request<DataDiscrepancy[]>('/discrepancies'),
  getReferenceWorkloadPreview: () =>
    request<{
      source_file: string;
      exists: boolean;
      odd_count: number;
      even_count: number;
      odd_rows: Record<string, unknown>[];
      even_rows: Record<string, unknown>[];
    }>('/reference/workload-preview'),
  parseUploadedWorkload: (filename: string, content_base64: string) =>
    request<{
      source_file: string;
      odd_count: number;
      even_count: number;
      odd_rows: Record<string, unknown>[];
      even_rows: Record<string, unknown>[];
    }>('/reference/parse-workload', {
      method: 'POST',
      body: JSON.stringify({ filename, content_base64 }),
    }),
  listMeetings: () => request<Meeting[]>('/meetings'),
  getMeetingConflicts: () =>
    request<{
      conflict_count: number;
      conflicts: {
        meeting_id: number;
        meeting_title: string;
        day: string;
        periods: number[];
        section: string;
        subject: string;
        faculty: string;
        reason: string;
      }[];
    }>('/meetings/conflicts'),
  createMeeting: (data: Partial<Meeting>) =>
    request<Meeting>('/meetings', { method: 'POST', body: JSON.stringify(data) }),
  cancelMeeting: (id: number) =>
    request<{ cancelled: boolean }>(`/meetings/${id}`, { method: 'DELETE' }),
  searchCommonSlots: (payload: {
    attendee_ids?: number[];
    day?: string;
    duration_minutes?: number;
    room_id?: number | null;
  }) =>
    request<{
      matching_slots: {
        day: string;
        start_period: number;
        duration_periods: number;
        duration_minutes: number;
        clock_time: string;
      }[];
      alternative_slots: {
        day: string;
        start_period: number;
        duration_periods: number;
        duration_minutes: number;
        clock_time: string;
      }[];
      day_conflicts: { period: number; busy_count: number; details: string[] }[];
    }>('/meetings/common-slots', { method: 'POST', body: JSON.stringify(payload) }),

  // Chat
  sendChat: (payload: {
    conversation_id: string;
    message: string;
    active_department_id?: number | null;
    active_section_ids?: number[];
    active_faculty_id?: number | null;
    selected_session?: Allocation | null;
  }) =>
    request<ChatResponse>('/chat', {
      method: 'POST',
      body: JSON.stringify({
        conversation_id: payload.conversation_id,
        message: payload.message,
        active_department_id: payload.active_department_id,
        active_section_ids: payload.active_section_ids,
        active_faculty_id: payload.active_faculty_id,
        selected_session: payload.selected_session
          ? {
              allocation_id: payload.selected_session.id,
              section_id: payload.selected_session.section_id,
              section_name: payload.selected_session.section_name,
              subject_id: payload.selected_session.subject_id,
              subject_code: payload.selected_session.subject_code,
              faculty_id: payload.selected_session.faculty_id,
              faculty_name: payload.selected_session.faculty_name,
              room_id: payload.selected_session.room_id,
              room_name: payload.selected_session.room_name,
              day: payload.selected_session.day,
              start_period: payload.selected_session.start_period,
              duration: payload.selected_session.duration,
            }
          : null,
      }),
    }),

  // Placement Intelligence
  placementOverview: () => request<PlacementOverview>('/placement/overview'),
  listPlacementStudents: (params?: { department_id?: number; section_id?: number; department_code?: string; section_name?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.department_id) qs.set('department_id', String(params.department_id));
    if (params?.section_id) qs.set('section_id', String(params.section_id));
    if (params?.department_code) qs.set('department_code', params.department_code);
    if (params?.section_name) qs.set('section_name', params.section_name);
    if (params?.search) qs.set('search', params.search);
    const qStr = qs.toString();
    return request<{ total: number; students: PlacementStudent[] }>(
      `/placement/students${qStr ? `?${qStr}` : ''}`,
    );
  },
  createPlacementStudent: (data: Record<string, unknown>) =>
    request<PlacementStudent>('/placement/students', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  previewStudentImport: async (file: File) => {
    const form = new FormData();
    form.append('file', file);
    const res = await fetch(`${API_BASE}/placement/import/preview`, {
      method: 'POST',
      credentials: 'same-origin',
      body: form,
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || 'Import preview failed');
    return res.json();
  },
  confirmStudentImport: async (file: File) => {
    const form = new FormData();
    form.append('file', file);
    const res = await fetch(`${API_BASE}/placement/import/confirm`, {
      method: 'POST',
      credentials: 'same-origin',
      body: form,
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || 'Import confirm failed');
    return res.json();
  },
  uploadStudentDocument: async (studentId: number, file: File, docType = 'resume') => {
    const form = new FormData();
    form.append('file', file);
    form.append('doc_type', docType);
    const res = await fetch(`${API_BASE}/placement/students/${studentId}/documents`, {
      method: 'POST',
      credentials: 'same-origin',
      body: form,
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || 'Document upload failed');
    return res.json();
  },
  inspectStudentGithub: (studentId: number, github_username?: string) =>
    request<Record<string, unknown>>(`/placement/students/${studentId}/github`, {
      method: 'POST',
      body: JSON.stringify({ github_username }),
    }),
  listPlacementConflicts: () => request<PlacementConflictItem[]>('/placement/conflicts'),
  resolvePlacementConflict: (conflictId: number, action: string, note = '') =>
    request<{ resolved: boolean }>(`/placement/conflicts/${conflictId}/resolve`, {
      method: 'POST',
      body: JSON.stringify({ action, note }),
    }),
  listCompanyRequirements: () => request<CompanyRequirementItem[]>('/placement/company-requirements'),
  analyzeCompanyRequirement: async (payload: {
    raw_text?: string;
    company_name?: string;
    role?: string;
    communication_type?: string;
    files?: File[];
  }) => {
    const form = new FormData();
    if (payload.raw_text) form.append('raw_text', payload.raw_text);
    if (payload.company_name) form.append('company_name', payload.company_name);
    if (payload.role) form.append('role', payload.role);
    if (payload.communication_type) form.append('communication_type', payload.communication_type);
    for (const f of payload.files || []) {
      form.append('files', f);
    }
    const res = await fetch(`${API_BASE}/placement/company-requirements/analyze`, {
      method: 'POST',
      credentials: 'same-origin',
      body: form,
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || 'JD analysis failed');
    return res.json() as Promise<CompanyRequirementItem>;
  },
  listStudentOffers: (studentId: number) =>
    request<{ student_id: number; register_number: string; derived_status: string; highest_active_lpa?: number | null; offers: PlacementOfferItem[] }>(
      `/placement/students/${studentId}/offers`,
    ),
  createStudentOffer: (studentId: number, data: Record<string, unknown>) =>
    request<{ created: boolean; offer_id: number; placement_status: string }>(
      `/placement/students/${studentId}/offers`,
      { method: 'POST', body: JSON.stringify(data) },
    ),
  updateOfferStatus: (offerId: number, offer_status: string) =>
    request<{ id: number; offer_status: string }>(`/placement/offers/${offerId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ offer_status }),
    }),
  listPlacementPolicies: () => request<PlacementPolicyItem[]>('/placement/policies'),
  createPlacementPolicy: (data: Record<string, unknown>) =>
    request<{ id: number; name: string }>('/placement/policies', {
      method: 'POST',
      body: JSON.stringify(data),
    }),
  updatePlacementPolicy: (policyId: number, data: Record<string, unknown>) =>
    request<{ id: number; name: string }>(`/placement/policies/${policyId}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }),
  evaluateCompanyRequirement: (reqId: number, sessionId: string, departmentId?: number | null) =>
    request<PlacementDataset>(
      `/placement/company-requirements/${reqId}/evaluate?session_id=${encodeURIComponent(sessionId)}${departmentId ? `&department_id=${departmentId}` : ''}`,
      { method: 'POST' },
    ),
  placementChat: (payload: {
    session_id: string;
    message: string;
    active_department_id?: number | null;
    active_section_ids?: number[];
  }) =>
    request<PlacementChatResponse>('/placement/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getPlacementContext: (sessionId: string) =>
    request<{ dataset: PlacementDataset; mandatory_conditions: Record<string, unknown>[]; execution_history: Record<string, unknown>[] }>(
      `/placement/context?session_id=${encodeURIComponent(sessionId)}`,
    ),
  resetPlacementContext: (sessionId: string) =>
    request<{ reset: boolean }>(`/placement/context/reset?session_id=${encodeURIComponent(sessionId)}`, {
      method: 'POST',
    }),
  exportPlacementDataset: async (sessionId: string, format: 'xlsx' | 'csv', title = '', separateSheets = false) => {
    const res = await fetch(`${API_BASE}/placement/export`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, export_format: format, title, separate_sheets: separateSheets }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || 'Export failed');
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `placement_dataset.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  },
  listPlacementReports: () => request<PlacementReportItem[]>('/placement/reports'),
  rerunPlacementReport: (reportId: number) =>
    request<{ report_id: number; title: string; rerun_result: PlacementDataset }>(`/placement/reports/${reportId}/rerun`, {
      method: 'POST',
    }),

  // Central Orchestrator
  listOrchestratorAgents: () =>
    request<{ agents: OrchestratorAgentInfo[] }>('/orchestrator/agents'),
  orchestratorChat: (payload: {
    session_id: string;
    message: string;
    mode: OrchestratorMode;
    active_department_id?: number | null;
    active_section_ids?: number[];
  }) =>
    request<OrchestratorChatResponse>('/orchestrator/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  resetOrchestrator: (sessionId: string) =>
    request<{ reset: boolean }>(`/orchestrator/reset?session_id=${encodeURIComponent(sessionId)}`, {
      method: 'POST',
    }),
};
