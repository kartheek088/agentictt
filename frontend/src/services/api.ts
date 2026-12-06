import type {
  AcademicConfig,
  Allocation,
  AppContextData,
  ChatResponse,
  CustomConstraint,
  DashboardStats,
  DataDiscrepancy,
  Department,
  Faculty,
  FacultyWorkloadItem,
  Meeting,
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
};
