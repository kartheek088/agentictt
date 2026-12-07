export type NavPage =
  | 'assistant'
  | 'overview'
  | 'workspace'
  | 'timetables'
  | 'workload'
  | 'meetings'
  | 'placement'
  | 'faculty'
  | 'subjects'
  | 'sections'
  | 'rooms'
  | 'constraints'
  | 'reconciliation'
  | 'settings';

export interface Department {
  id: number;
  name: string;
  code: string;
}

export interface Faculty {
  id: number;
  name: string;
  department_id: number;
  department_code?: string;
  max_periods_per_day: number;
  max_periods_per_week: number;
  designation: string;
  is_hod: boolean;
  responsibilities: string;
  declared_workload_hours: number;
  max_consecutive_theory: number;
  max_consecutive_lab: number;
  min_non_teaching_periods: number;
  external_commitments: Record<string, unknown>[];
  availability: Record<string, number[]>;
  eligible_subject_ids: number[];
  eligible_subject_codes: string[];
}

export interface Subject {
  id: number;
  name: string;
  code: string;
  short_code: string;
  department_id: number;
  department_code?: string;
  semester: number;
  subject_type: 'theory' | 'laboratory';
  is_integrated: boolean;
  activity_type: string;
}

export interface Section {
  id: number;
  department_id: number;
  department_code?: string;
  academic_year: number;
  semester: number;
  name: string;
  student_count: number;
  batch: string;
  programme: string;
  periods_per_day: number;
  class_advisor: string;
}

export interface Room {
  id: number;
  name: string;
  room_type: 'classroom' | 'laboratory';
  capacity: number;
  is_assumed: boolean;
  availability: Record<string, number[]>;
  compatible_subject_ids: number[];
  compatible_subject_codes: string[];
}

export interface TeachingAssignment {
  id: number;
  section_id: number;
  subject_id: number;
  faculty_id: number;
  periods_per_week: number;
  num_sessions: number;
  session_duration: number;
  subgroup: string;
  assignment_role: string;
  source_workload_expr: string;
  section_name?: string;
  subject_name?: string;
  subject_code?: string;
  subject_short_code?: string;
  subject_type?: string;
  faculty_name?: string;
}

export interface PeriodTiming {
  period: number;
  start: string;
  end: string;
}

export interface BreakTiming {
  after_period: number;
  label: string;
  start: string;
  end: string;
}

export interface AcademicConfig {
  id: number;
  college_name: string;
  academic_year_label: string;
  term: string;
  timezone: string;
  working_days: string[];
  periods_per_day: number;
  period_timings: PeriodTiming[];
  breaks: BreakTiming[];
  lunch_after_period: number;
  lunch_start: string;
  lunch_end: string;
  default_max_periods_per_day: number;
  default_max_periods_per_week: number;
  default_max_consecutive_theory: number;
}

export interface CustomConstraint {
  id: number;
  constraint_type: string;
  section_id?: number | null;
  subject_id?: number | null;
  faculty_id?: number | null;
  room_id?: number | null;
  day?: string | null;
  date_str?: string | null;
  periods?: number[] | null;
  hardness: 'hard' | 'soft';
  is_recurring: boolean;
  is_active: boolean;
  description: string;
  created_at: string;
  section_name?: string | null;
  subject_code?: string | null;
  faculty_name?: string | null;
  room_name?: string | null;
}

export interface Meeting {
  id: number;
  title: string;
  meeting_type: string;
  organizer_id?: number | null;
  required_attendee_ids: number[];
  optional_attendee_ids: number[];
  day: string;
  date_str?: string | null;
  start_period: number;
  duration_periods: number;
  duration_minutes: number;
  is_fixed: boolean;
  is_recurring: boolean;
  room_id?: number | null;
  priority: string;
  status: string;
  notes: string;
  created_at: string;
  organizer_name?: string | null;
  required_attendee_names: string[];
  room_name?: string | null;
}

export interface DataDiscrepancy {
  id: number;
  category: string;
  classification: string;
  entity_ref: string;
  source_value: string;
  normalized_value: string;
  notes: string;
}

export interface FacultyWorkloadItem {
  faculty_id: number;
  name: string;
  designation: string;
  is_hod: boolean;
  responsibilities: string;
  declared_workload_hours: number;
  allocated_periods: number;
  lab_periods: number;
  max_periods_per_day: number;
  max_periods_per_week: number;
  max_consecutive_theory_limit: number;
  max_consecutive_theory_observed: number;
  excessive_consecutive_days: { day: string; consecutive_theory: number }[];
  daily_distribution: Record<string, number>;
  remaining_weekly_capacity: number;
  meetings: { id: number; title: string; day: string; start_period: number; duration_periods: number }[];
  external_commitments: { department: string; semester: string; subject: string; hours: number }[];
}

export interface Allocation {
  id?: number;
  section_id: number;
  section_name: string;
  subject_id: number;
  subject_code: string;
  subject_short_code: string;
  subject_name: string;
  subject_type: string;
  activity_type: string;
  faculty_id: number;
  faculty_name: string;
  room_id: number;
  room_name: string;
  day: string;
  start_period: number;
  duration: number;
  subgroup: string;
  is_locked: boolean;
}

export interface ValidationViolation {
  category: string;
  severity: 'hard' | 'soft' | 'warning';
  description: string;
  affected_allocations: Record<string, unknown>[];
}

export interface ValidationReport {
  is_valid: boolean;
  violation_count: number;
  hard_violation_count: number;
  soft_violation_count: number;
  warning_count?: number;
  violations: ValidationViolation[];
  assumptions?: string[];
  checked_at: string;
}

export interface GenerationContext {
  generation_mode?: string;
  optimization_profile?: string;
  preserve_existing?: boolean;
  context_version?: number;
  applied_constraints?: { id?: number; type?: string; hardness?: string; day?: string | null; description?: string }[];
  scheduled_meetings?: { id?: number; title?: string; day?: string; start_period?: number }[];
  assumptions?: string[];
  is_mandatory?: boolean;
}

export interface Timetable {
  id: number;
  version: number;
  created_at: string;
  status: string;
  solver_duration_ms: number;
  objective_value?: number | null;
  is_active: boolean;
  is_baseline_imported: boolean;
  validation_status: string;
  validation_report: ValidationReport;
  section_ids: number[];
  notes: string;
  generation_context?: GenerationContext;
  allocations: Allocation[];
}

export interface TimetableSummary {
  id: number;
  version: number;
  created_at: string;
  status: string;
  solver_duration_ms: number;
  objective_value?: number | null;
  is_active: boolean;
  is_baseline_imported: boolean;
  validation_status: string;
  violation_count: number;
  section_ids: number[];
  allocation_count: number;
  notes: string;
  generation_context?: GenerationContext;
}

export interface AppContextData {
  active_department_id?: number | null;
  active_department_name?: string | null;
  active_section_ids: number[];
  active_timetable_id?: number | null;
  active_timetable_version?: number | null;
  active_faculty_id?: number | null;
  ai_available: boolean;
  gemini_model: string;
}

export interface DashboardStats {
  departments_count: number;
  faculty_count: number;
  sections_count: number;
  subjects_count: number;
  classrooms_count: number;
  laboratories_count: number;
  teaching_assignments_count: number;
  active_constraints_count: number;
  meetings_count: number;
  discrepancies_count: number;
  timetables_count: number;
  active_timetable?: TimetableSummary | null;
  ai_available: boolean;
}

export interface ToolExecutionSummary {
  tool_name: string;
  status: 'success' | 'error';
  summary: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  tool_executions?: ToolExecutionSummary[];
  error?: string | null;
  timestamp: string;
}

export interface ChatResponse {
  conversation_id: string;
  reply: string;
  tool_executions: ToolExecutionSummary[];
  timetable_changed: boolean;
  timetable_id?: number | null;
  timetable_version?: number | null;
  validation_summary?: ValidationReport | null;
  generation_context?: GenerationContext | null;
  error?: string | null;
}

export interface PlacementOverview {
  total_students: number;
  unplaced_students: number;
  placed_students: number;
  open_conflicts: number;
  company_requirements: number;
  reports_count: number;
  active_policies: number;
  departments?: string[];
  sections?: string[];
  supported_fields: string[];
  dataset_version_hash: string;
}

export interface PlacementStudent {
  id: number;
  register_number: string;
  name: string;
  department_id?: number | null;
  department: string;
  section_id?: number | null;
  section: string;
  graduation_batch: string;
  cgpa?: number | null;
  academic_percentage?: number | null;
  tenth_percentage?: number | null;
  twelfth_percentage?: number | null;
  standing_arrears?: number | null;
  history_of_arrears?: number | null;
  placement_status: string;
  placed_company: string;
  linkedin_url: string;
  github_username: string;
  technical_skills: string[];
  programming_languages: string[];
  frameworks: string[];
  tools_technologies: string[];
  projects: Record<string, unknown>[];
  internships: Record<string, unknown>[];
  certifications: string[];
  verification_status: string;
  conflict_status: string;
}

export interface PlacementConflictItem {
  id: number;
  student_id?: number | null;
  register_number: string;
  conflict_type: string;
  field_name: string;
  existing_value: string;
  incoming_value: string;
  existing_source: string;
  incoming_source: string;
  status: string;
}

export interface CompanyRequirementItem {
  id: number;
  company_name: string;
  role: string;
  source_filename: string;
  communication_type?: string;
  eligible_departments: string[];
  graduation_batch: string;
  min_cgpa?: number | null;
  min_percentage?: number | null;
  max_standing_arrears?: number | null;
  allow_history_of_arrears?: boolean | null;
  mandatory_skills: string[];
  preferred_skills: string[];
  internship_requirements: string;
  opportunity_type?: string;
  compensation_raw?: string;
  compensation_min_lpa?: number | null;
  compensation_max_lpa?: number | null;
  placed_students_allowed?: boolean | null;
  upgrade_allowed?: boolean | null;
  administrative_notes?: string[];
  ambiguities?: string[];
  conflicts?: string[];
  extraction_notes: string;
}

export interface PlacementOfferItem {
  id: number;
  offer_uid: string;
  company_name: string;
  job_role: string;
  drive_id: string;
  offer_date: string;
  offer_type: string;
  total_annual_ctc?: number | null;
  normalized_lpa?: number | null;
  internship_stipend?: number | null;
  currency: string;
  compensation_period: string;
  offer_status: string;
  source_ref: string;
  updated_at?: string;
}

export interface PlacementPolicyItem {
  id: number;
  name: string;
  department_id?: number | null;
  cgpa_to_percentage_multiplier?: number | null;
  cgpa_to_percentage_offset?: number | null;
  allow_placed_students?: boolean | null;
  allow_package_upgrade?: boolean | null;
  require_strictly_higher_package?: boolean | null;
  min_absolute_upgrade_lpa?: number | null;
  min_percentage_upgrade?: number | null;
  max_offers_per_student?: number | null;
  counted_offer_statuses: string[];
  count_withdrawn_declined_revoked: boolean;
  separate_internship_and_fulltime: boolean;
  comparison_reference: string;
  is_active: boolean;
}

export interface PlacementDataset {
  columns: string[];
  rows: Record<string, unknown>[];
  review_required_rows?: Record<string, unknown>[];
  mandatory_conditions?: Record<string, unknown>[];
  preferred_conditions?: Record<string, unknown>[];
  unsupported_columns?: string[];
  blocked_confidential_columns?: string[];
  matched_count?: number;
  review_required_count?: number;
  excluded_count?: number;
  dataset_version_hash: string;
}

export interface PlacementChatResponse {
  session_id: string;
  reply: string;
  tool_executions: ToolExecutionSummary[];
  dataset: PlacementDataset;
  error?: string | null;
}

export interface PlacementReportItem {
  id: number;
  session_id: string;
  title: string;
  prompt: string;
  interpreted_constraints: Record<string, unknown>;
  columns: string[];
  row_count: number;
  export_format: string;
  dataset_version_hash: string;
  created_at?: string;
}

export type OrchestratorMode = 'auto' | 'timetable' | 'placement';

export interface OrchestratorAgentInfo {
  agent_id: string;
  name: string;
  description: string;
  capabilities: string[];
  available: boolean;
  status_note: string;
}

export interface OrchestratorChatResponse {
  session_id: string;
  mode: OrchestratorMode;
  handled_by_agent: string;
  handled_by_name: string;
  routing_reason: string;
  reply: string;
  tool_executions: ToolExecutionSummary[];
  placement_dataset?: PlacementDataset | null;
  timetable_changed?: boolean;
  clarification_needed?: boolean;
  suggested_agent?: string;
  error?: string | null;
}
