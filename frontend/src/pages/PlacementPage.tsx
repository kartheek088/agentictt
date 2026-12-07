import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Briefcase,
  Sparkles,
  Users,
  FileText,
  History,
  Send,
  RotateCcw,
  Download,
  Upload,
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Wrench,
  Github,
  Plus,
  RefreshCw,
} from 'lucide-react';
import { api } from '../services/api';
import { MarkdownContent } from '../components/MarkdownContent';
import type {
  ChatMessage,
  CompanyRequirementItem,
  PlacementConflictItem,
  PlacementDataset,
  PlacementOfferItem,
  PlacementOverview,
  PlacementPolicyItem,
  PlacementReportItem,
  PlacementStudent,
} from '../types';

interface PlacementPageProps {
  aiAvailable: boolean;
}

type PlacementTab = 'agent' | 'students' | 'company' | 'reports';

const PLACEMENT_EXAMPLES = [
  'Show all unplaced students with CGPA >= 7.5 and no standing arrears.',
  'Find students with Python backend or FastAPI project evidence.',
  'Show only register_number, name, cgpa, and technical_skills sorted by CGPA.',
  'Evaluate students against the latest uploaded company JD.',
];

export const PlacementPage: React.FC<PlacementPageProps> = ({ aiAvailable }) => {
  const [tab, setTab] = useState<PlacementTab>('agent');
  const [sessionId, setSessionId] = useState(() =>
    typeof crypto !== 'undefined' && crypto.randomUUID ? `pl-${crypto.randomUUID()}` : `pl-${Date.now()}`,
  );
  const [selectedDeptCode, setSelectedDeptCode] = useState<string>('');
  const [selectedSectionName, setSelectedSectionName] = useState<string>('');

  const [overview, setOverview] = useState<PlacementOverview | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [dataset, setDataset] = useState<PlacementDataset>({
    columns: [],
    rows: [],
    dataset_version_hash: '',
  });
  const [interpretedConditions, setInterpretedConditions] = useState<Record<string, unknown>[]>([]);
  const [statusBanner, setStatusBanner] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Student DB tab state
  const [students, setStudents] = useState<PlacementStudent[]>([]);
  const [studentSearch, setStudentSearch] = useState('');
  const [conflicts, setConflicts] = useState<PlacementConflictItem[]>([]);
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importPreview, setImportPreview] = useState<Record<string, unknown> | null>(null);
  const [showAddStudent, setShowAddStudent] = useState(false);
  const [newStudent, setNewStudent] = useState({
    register_number: '',
    name: '',
    graduation_batch: '2026',
    cgpa: '',
    academic_percentage: '',
    standing_arrears: '0',
    technical_skills: '',
  });

  // Company JD tab state
  const [companyReqs, setCompanyReqs] = useState<CompanyRequirementItem[]>([]);
  const [jdText, setJdText] = useState('');
  const [jdCompany, setJdCompany] = useState('');
  const [jdRole, setJdRole] = useState('');
  const [jdFiles, setJdFiles] = useState<File[]>([]);
  const [separateSheets, setSeparateSheets] = useState(false);

  // Offers & Policy state
  const [offerStudent, setOfferStudent] = useState<PlacementStudent | null>(null);
  const [studentOffers, setStudentOffers] = useState<PlacementOfferItem[]>([]);
  const [newOffer, setNewOffer] = useState({
    company_name: '',
    job_role: '',
    total_annual_ctc: '',
    offer_type: 'full_time',
    offer_status: 'received',
  });
  const [showPolicyPanel, setShowPolicyPanel] = useState(false);
  const [policies, setPolicies] = useState<PlacementPolicyItem[]>([]);
  const [policyForm, setPolicyForm] = useState({
    name: 'Institutional Placement Policy',
    allow_placed_students: true,
    allow_package_upgrade: true,
    require_strictly_higher_package: true,
    min_absolute_upgrade_lpa: '',
    max_offers_per_student: '',
    cgpa_to_percentage_multiplier: '',
  });

  // Reports tab state
  const [reports, setReports] = useState<PlacementReportItem[]>([]);

  const chatEndRef = useRef<HTMLDivElement>(null);

  const loadPlacementData = useCallback(async () => {
    try {
      const [ov, stList, confList, reqs, reps, pols] = await Promise.all([
        api.placementOverview(),
        api.listPlacementStudents({
          department_code: selectedDeptCode || undefined,
          section_name: selectedSectionName || undefined,
          search: studentSearch || undefined,
        }),
        api.listPlacementConflicts(),
        api.listCompanyRequirements(),
        api.listPlacementReports(),
        api.listPlacementPolicies(),
      ]);
      setOverview(ov);
      setStudents(stList.students);
      setConflicts(confList);
      setCompanyReqs(reqs);
      setReports(reps);
      setPolicies(pols);
    } catch (err) {
      setStatusBanner({
        type: 'err',
        text: err instanceof Error ? err.message : 'Failed to load placement data',
      });
    }
  }, [selectedDeptCode, selectedSectionName, studentSearch]);

  useEffect(() => {
    loadPlacementData();
  }, [loadPlacementData]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const handleSendChat = async (promptText?: string) => {
    const text = (promptText ?? input).trim();
    if (!text || sending) return;
    setInput('');
    setStatusBanner(null);

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: text,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };
    setMessages((prev) => [...prev, userMsg]);
    setSending(true);

    try {
      const res = await api.placementChat({
        session_id: sessionId,
        message: text,
      });
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: res.reply,
          tool_executions: res.tool_executions,
          error: res.error,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ]);
      if (res.dataset) {
        setDataset(res.dataset);
        setInterpretedConditions(res.dataset.mandatory_conditions || []);
      }
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: 'assistant',
          content: err instanceof Error ? err.message : 'Placement agent request failed.',
          error: 'request_failed',
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleResetContext = async () => {
    await api.resetPlacementContext(sessionId);
    const newSid =
      typeof crypto !== 'undefined' && crypto.randomUUID ? `pl-${crypto.randomUUID()}` : `pl-${Date.now()}`;
    setSessionId(newSid);
    setMessages([]);
    setDataset({ columns: [], rows: [], dataset_version_hash: '' });
    setInterpretedConditions([]);
    setStatusBanner({ type: 'ok', text: 'Placement context reset.' });
  };

  const handleExport = async (fmt: 'xlsx' | 'csv') => {
    try {
      setStatusBanner(null);
      await api.exportPlacementDataset(sessionId, fmt, 'Placement Dataset Export', separateSheets);
      await loadPlacementData();
      setStatusBanner({ type: 'ok', text: `Exported validated ${fmt.toUpperCase()} dataset.` });
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'Export failed' });
    }
  };

  const handlePreviewImport = async (file: File) => {
    try {
      setImportFile(file);
      const prev = await api.previewStudentImport(file);
      setImportPreview(prev);
      setStatusBanner(null);
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'Preview failed' });
    }
  };

  const handleConfirmImport = async () => {
    if (!importFile) return;
    try {
      const res = await api.confirmStudentImport(importFile);
      setImportPreview(null);
      setImportFile(null);
      await loadPlacementData();
      setStatusBanner({
        type: 'ok',
        text: `Imported: ${res.added} added, ${res.updated} updated, ${res.unchanged} unchanged, ${res.conflicts_flagged} conflicts flagged.`,
      });
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'Import failed' });
    }
  };

  const handleCreateStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createPlacementStudent({
        register_number: newStudent.register_number,
        name: newStudent.name,
        department_code: selectedDeptCode,
        section_name: selectedSectionName,
        graduation_batch: newStudent.graduation_batch,
        cgpa: newStudent.cgpa ? parseFloat(newStudent.cgpa) : null,
        academic_percentage: newStudent.academic_percentage
          ? parseFloat(newStudent.academic_percentage)
          : null,
        standing_arrears: newStudent.standing_arrears ? parseInt(newStudent.standing_arrears, 10) : 0,
        technical_skills: newStudent.technical_skills
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setShowAddStudent(false);
      setNewStudent({
        register_number: '',
        name: '',
        graduation_batch: '2026',
        cgpa: '',
        academic_percentage: '',
        standing_arrears: '0',
        technical_skills: '',
      });
      await loadPlacementData();
      setStatusBanner({ type: 'ok', text: 'Student record added.' });
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'Failed to add student' });
    }
  };

  const handleResumeUpload = async (studentId: number, file: File) => {
    try {
      const res = await api.uploadStudentDocument(studentId, file, 'resume');
      await loadPlacementData();
      if (res.duplicate) {
        setStatusBanner({ type: 'ok', text: res.message });
      } else if (res.parse_status === 'failed') {
        setStatusBanner({ type: 'err', text: `Resume parse failed: ${res.parse_error}` });
      } else {
        setStatusBanner({
          type: 'ok',
          text: `Resume v${res.version} parsed (${res.extracted_skills_count} skills, ${res.extracted_projects_count} projects).`,
        });
      }
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'Upload failed' });
    }
  };

  const handleGithubInspect = async (studentId: number) => {
    try {
      const res = await api.inspectStudentGithub(studentId);
      await loadPlacementData();
      if (res.success) {
        setStatusBanner({ type: 'ok', text: `Inspected GitHub @${res.username}: ${res.repos_analyzed} repos.` });
      } else {
        setStatusBanner({ type: 'err', text: String(res.error || 'GitHub inspection failed') });
      }
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'GitHub inspection failed' });
    }
  };

  const handleResolveConflict = async (conflictId: number, action: string) => {
    try {
      await api.resolvePlacementConflict(conflictId, action);
      await loadPlacementData();
      setStatusBanner({ type: 'ok', text: `Conflict #${conflictId} resolved (${action}).` });
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'Failed to resolve conflict' });
    }
  };

  const handleAnalyzeJd = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await api.analyzeCompanyRequirement({
        raw_text: jdText,
        company_name: jdCompany,
        role: jdRole,
        files: jdFiles,
      });
      setJdText('');
      setJdCompany('');
      setJdRole('');
      setJdFiles([]);
      await loadPlacementData();
      setStatusBanner({ type: 'ok', text: `Analyzed communication for ${created.company_name} (${created.role}).` });
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'JD analysis failed' });
    }
  };

  const openStudentOffers = async (s: PlacementStudent) => {
    setOfferStudent(s);
    const res = await api.listStudentOffers(s.id);
    setStudentOffers(res.offers);
  };

  const handleAddOffer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!offerStudent) return;
    try {
      await api.createStudentOffer(offerStudent.id, {
        company_name: newOffer.company_name,
        job_role: newOffer.job_role,
        total_annual_ctc: newOffer.total_annual_ctc ? parseFloat(newOffer.total_annual_ctc) : null,
        offer_type: newOffer.offer_type,
        offer_status: newOffer.offer_status,
      });
      setNewOffer({ company_name: '', job_role: '', total_annual_ctc: '', offer_type: 'full_time', offer_status: 'received' });
      const res = await api.listStudentOffers(offerStudent.id);
      setStudentOffers(res.offers);
      await loadPlacementData();
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'Failed to add offer' });
    }
  };

  const handleSavePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const payload = {
        name: policyForm.name,
        allow_placed_students: policyForm.allow_placed_students,
        allow_package_upgrade: policyForm.allow_package_upgrade,
        require_strictly_higher_package: policyForm.require_strictly_higher_package,
        min_absolute_upgrade_lpa: policyForm.min_absolute_upgrade_lpa ? parseFloat(policyForm.min_absolute_upgrade_lpa) : null,
        max_offers_per_student: policyForm.max_offers_per_student ? parseInt(policyForm.max_offers_per_student, 10) : null,
        cgpa_to_percentage_multiplier: policyForm.cgpa_to_percentage_multiplier ? parseFloat(policyForm.cgpa_to_percentage_multiplier) : null,
      };
      if (policies[0]) {
        await api.updatePlacementPolicy(policies[0].id, payload);
      } else {
        await api.createPlacementPolicy(payload);
      }
      setShowPolicyPanel(false);
      await loadPlacementData();
      setStatusBanner({ type: 'ok', text: 'Placement policy saved.' });
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'Failed to save policy' });
    }
  };

  const handleEvaluateJd = async (reqId: number) => {
    try {
      const res = await api.evaluateCompanyRequirement(reqId, sessionId);
      setDataset(res);
      setInterpretedConditions(res.mandatory_conditions || []);
      setTab('agent');
      setStatusBanner({
        type: 'ok',
        text: `Evaluated JD: ${res.matched_count ?? res.rows.length} matched, ${res.review_required_count ?? 0} review required.`,
      });
    } catch (err) {
      setStatusBanner({ type: 'err', text: err instanceof Error ? err.message : 'Evaluation failed' });
    }
  };

  const formatCell = (val: unknown): string => {
    if (val === null || val === undefined) return '—';
    if (Array.isArray(val)) {
      return val
        .map((x) => (typeof x === 'object' && x !== null ? (x as Record<string, unknown>).skill || (x as Record<string, unknown>).title || JSON.stringify(x) : String(x)))
        .join(', ');
    }
    if (typeof val === 'object') return JSON.stringify(val);
    return String(val);
  };

  return (
    <div className="flex h-full flex-col bg-slate-950 text-slate-100">
      {/* Header */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/70 px-5 py-3">
        <div>
          <h1 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
            <Briefcase className="h-4 w-4 text-indigo-400" />
            Placement Intelligence Workspace
          </h1>
          <p className="text-[11px] text-slate-400">
            Students: {overview?.total_students ?? 0} • Unplaced: {overview?.unplaced_students ?? 0} • Open Conflicts:{' '}
            {overview?.open_conflicts ?? 0} • AI: {aiAvailable ? 'Configured' : 'Unavailable (deterministic mode active)'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedDeptCode}
            onChange={(e) => setSelectedDeptCode(e.target.value)}
            className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All Departments</option>
            {(overview?.departments || []).map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>

          <select
            value={selectedSectionName}
            onChange={(e) => setSelectedSectionName(e.target.value)}
            className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All Sections</option>
            {(overview?.sections || []).map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <button
            onClick={() => setShowPolicyPanel((v) => !v)}
            className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
          >
            Policy ({policies.length})
          </button>

          <div className="flex rounded-md border border-slate-800 bg-slate-900 p-0.5 text-xs">
            {(
              [
                ['agent', 'Agent Workspace', Sparkles],
                ['students', 'Student Database', Users],
                ['company', 'Company JDs', FileText],
                ['reports', 'Reports', History],
              ] as const
            ).map(([id, label, Icon]) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium transition-colors ${
                  tab === id ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-slate-100'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </button>
            ))}
          </div>
        </div>
      </header>

      {showPolicyPanel && (
        <form onSubmit={handleSavePolicy} className="mx-5 mt-3 rounded-lg border border-indigo-500/40 bg-slate-900 p-4 text-xs space-y-3">
          <div className="flex items-center justify-between font-semibold text-indigo-300">
            <span>Institutional Placement Policy Configuration</span>
            <button type="button" onClick={() => setShowPolicyPanel(false)} className="text-slate-400 hover:text-white">×</button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3">
            <div>
              <label htmlFor="pol-name" className="block text-[11px] font-medium text-slate-300 mb-1">
                Policy Name *
              </label>
              <input
                id="pol-name"
                required
                value={policyForm.name}
                onChange={(e) => setPolicyForm({ ...policyForm, name: e.target.value })}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label htmlFor="pol-max-offers" className="block text-[11px] font-medium text-slate-300 mb-1">
                Max Offers / Student (optional)
              </label>
              <input
                id="pol-max-offers"
                type="number"
                min={1}
                placeholder="No limit"
                value={policyForm.max_offers_per_student}
                onChange={(e) => setPolicyForm({ ...policyForm, max_offers_per_student: e.target.value })}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label htmlFor="pol-min-upgrade" className="block text-[11px] font-medium text-slate-300 mb-1">
                Min Upgrade Delta (LPA, optional)
              </label>
              <input
                id="pol-min-upgrade"
                type="number"
                step="0.1"
                placeholder="e.g. 1.5"
                value={policyForm.min_absolute_upgrade_lpa}
                onChange={(e) => setPolicyForm({ ...policyForm, min_absolute_upgrade_lpa: e.target.value })}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
            </div>
            <div>
              <label htmlFor="pol-cgpa-mult" className="block text-[11px] font-medium text-slate-300 mb-1">
                CGPA → % Multiplier (optional)
              </label>
              <input
                id="pol-cgpa-mult"
                type="number"
                step="0.1"
                placeholder="e.g. 10"
                value={policyForm.cgpa_to_percentage_multiplier}
                onChange={(e) => setPolicyForm({ ...policyForm, cgpa_to_percentage_multiplier: e.target.value })}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={policyForm.allow_placed_students}
                onChange={(e) => setPolicyForm({ ...policyForm, allow_placed_students: e.target.checked })}
              />
              Allow placed students
            </label>
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={policyForm.allow_package_upgrade}
                onChange={(e) => setPolicyForm({ ...policyForm, allow_package_upgrade: e.target.checked })}
              />
              Allow package upgrades
            </label>
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={policyForm.require_strictly_higher_package}
                onChange={(e) => setPolicyForm({ ...policyForm, require_strictly_higher_package: e.target.checked })}
              />
              Require strictly higher CTC
            </label>
            <button type="submit" className="ml-auto rounded bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500">
              Save Policy
            </button>
          </div>
        </form>
      )}

      {statusBanner && (
        <div
          className={`mx-5 mt-3 flex items-center justify-between rounded-md border px-3 py-2 text-xs ${
            statusBanner.type === 'ok'
              ? 'border-emerald-700/50 bg-emerald-950/30 text-emerald-200'
              : 'border-rose-700/50 bg-rose-950/30 text-rose-200'
          }`}
        >
          <span className="flex items-center gap-2">
            {statusBanner.type === 'ok' ? <CheckCircle2 className="h-3.5 w-3.5" /> : <AlertTriangle className="h-3.5 w-3.5" />}
            {statusBanner.text}
          </span>
          <button onClick={() => setStatusBanner(null)} className="text-slate-400 hover:text-white">
            ×
          </button>
        </div>
      )}

      {/* Tab 1: Agent Workspace */}
      {tab === 'agent' && (
        <div className="flex flex-1 min-h-0 flex-col lg:flex-row">
          <div className="flex w-full lg:w-[40%] flex-col border-r border-slate-800 bg-slate-950/60">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2">
              <span className="text-xs font-semibold text-slate-200 flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5 text-indigo-400" />
                Placement Agent
              </span>
              <button
                onClick={handleResetContext}
                className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800"
              >
                <RotateCcw className="h-3 w-3" />
                Reset Context
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {messages.length === 0 ? (
                <div className="space-y-3">
                  <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3 text-xs text-slate-300">
                    Ask me to filter students by dynamic academic criteria, analyze project/resume evidence, classify domains, match company JDs, or prepare Excel/CSV datasets.
                  </div>
                  <div className="space-y-1.5">
                    {PLACEMENT_EXAMPLES.map((ex) => (
                      <button
                        key={ex}
                        onClick={() => handleSendChat(ex)}
                        className="block w-full rounded-md border border-slate-800 bg-slate-900/40 px-3 py-2 text-left text-xs text-slate-300 hover:border-indigo-500/50 hover:bg-slate-900"
                      >
                        {ex}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((m) => (
                  <div key={m.id} className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                    <div
                      className={`max-w-[94%] rounded-lg px-3.5 py-2.5 text-xs ${
                        m.role === 'user'
                          ? 'whitespace-pre-wrap bg-indigo-600/25 border border-indigo-500/30 text-slate-100'
                          : 'bg-slate-900 border border-slate-800 text-slate-200'
                      }`}
                    >
                      {m.tool_executions && m.tool_executions.length > 0 && (
                        <details className="mb-2 rounded border border-slate-800 bg-slate-950/50 px-2 py-1 text-[11px] text-slate-400">
                          <summary className="cursor-pointer select-none flex items-center gap-1.5 text-slate-300">
                            <Wrench className="h-3 w-3 text-emerald-400" />
                            Used {m.tool_executions.length} tool(s):{' '}
                            <span className="font-mono">{m.tool_executions.map((t) => t.tool_name).join(', ')}</span>
                          </summary>
                          <div className="mt-1.5 space-y-1 border-t border-slate-800 pt-1">
                            {m.tool_executions.map((te, idx) => (
                              <div key={idx}>
                                <span className="font-mono text-slate-300">{te.tool_name}</span>: {te.summary}
                              </div>
                            ))}
                          </div>
                        </details>
                      )}
                      {m.role === 'assistant' ? <MarkdownContent content={m.content} /> : m.content}
                    </div>
                    <span className="mt-1 text-[10px] text-slate-500">{m.timestamp}</span>
                  </div>
                ))
              )}
              {sending && (
                <div className="flex items-center gap-2 text-xs text-slate-400">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-400" />
                  <span>Evaluating placement evidence...</span>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            <div className="border-t border-slate-800 bg-slate-900/40 p-3 flex items-end gap-2">
              <textarea
                rows={2}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleSendChat();
                  }
                }}
                placeholder="Ask for student lists, skill evidence, JD eligibility, or follow-up filters..."
                className="flex-1 resize-none rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
              />
              <button
                type="button"
                onClick={() => handleSendChat()}
                disabled={sending || !input.trim()}
                aria-label="Send message"
                className="rounded-md bg-indigo-600 p-2.5 text-white hover:bg-indigo-500 disabled:opacity-40"
              >
                <Send className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* Right Panel: Validated Dataset Preview & Export */}
          <div className="flex flex-1 flex-col min-w-0 p-4 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div>
                <h2 className="text-xs font-semibold text-slate-200">
                  Validated Result Dataset ({dataset.rows.length} rows)
                </h2>
                {interpretedConditions.length > 0 && (
                  <p className="text-[11px] text-slate-400 font-mono truncate max-w-2xl">
                    Conditions: {JSON.stringify(interpretedConditions)}
                  </p>
                )}
              </div>
              {dataset.rows.length > 0 && (
                <div className="flex items-center gap-2">
                  <label className="flex items-center gap-1.5 text-[11px] text-slate-300">
                    <input
                      type="checkbox"
                      checked={separateSheets}
                      onChange={(e) => setSeparateSheets(e.target.checked)}
                    />
                    Separate Excel Sheets
                  </label>
                  <button
                    onClick={() => handleExport('xlsx')}
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Export Excel
                  </button>
                  <button
                    onClick={() => handleExport('csv')}
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Export CSV
                  </button>
                </div>
              )}
            </div>

            <div className="flex-1 overflow-auto rounded-lg border border-slate-800 bg-slate-900/40">
              {dataset.rows.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center p-8 text-center text-xs text-slate-400 space-y-3">
                  {(overview?.total_students ?? 0) === 0 ? (
                    <>
                      <p className="max-w-md text-slate-300">
                        No student records have been imported into the Placement database yet.
                      </p>
                      <div className="flex flex-wrap justify-center gap-2">
                        <button
                          type="button"
                          onClick={() => setTab('students')}
                          className="rounded-md bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500"
                        >
                          Open Student Database
                        </button>
                        <button
                          type="button"
                          onClick={() => setTab('company')}
                          className="rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 font-medium text-slate-200 hover:bg-slate-800"
                        >
                          Add a Company JD
                        </button>
                      </div>
                    </>
                  ) : (overview?.company_requirements ?? 0) === 0 ? (
                    <>
                      <p className="max-w-md text-slate-300">
                        {overview?.total_students} student(s) ready. Ask the Placement Agent a question or upload a company communication to generate a validated shortlist.
                      </p>
                      <button
                        type="button"
                        onClick={() => setTab('company')}
                        className="rounded-md bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500"
                      >
                        Add a Company JD
                      </button>
                    </>
                  ) : (
                    <p className="max-w-md text-slate-400">
                      No active dataset yet (or 0 students matched the latest query). Ask the Placement Agent or evaluate a Company JD.
                    </p>
                  )}
                </div>
              ) : (
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="sticky top-0 bg-slate-900 border-b border-slate-800">
                    <tr>
                      {dataset.columns.map((col) => (
                        <th key={col} className="whitespace-nowrap px-3 py-2 font-semibold text-slate-300">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {dataset.rows.map((row, idx) => (
                      <tr key={String(row.register_number || idx)} className="hover:bg-slate-900/60">
                        {dataset.columns.map((col) => (
                          <td key={col} className="px-3 py-2 text-slate-300 max-w-xs truncate">
                            {formatCell(row[col])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>

          {offerStudent && (
            <div className="rounded-lg border border-indigo-500/40 bg-slate-900 p-4 text-xs space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-indigo-300">
                  Placement History: {offerStudent.name} ({offerStudent.register_number}) — Status: {offerStudent.placement_status}
                </span>
                <button onClick={() => setOfferStudent(null)} className="text-slate-400 hover:text-white">×</button>
              </div>
              <form onSubmit={handleAddOffer} className="grid grid-cols-2 md:grid-cols-5 gap-2">
                <input
                  required
                  placeholder="Company Name"
                  value={newOffer.company_name}
                  onChange={(e) => setNewOffer({ ...newOffer, company_name: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
                />
                <input
                  placeholder="Role"
                  value={newOffer.job_role}
                  onChange={(e) => setNewOffer({ ...newOffer, job_role: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
                />
                <input
                  placeholder="CTC (LPA)"
                  value={newOffer.total_annual_ctc}
                  onChange={(e) => setNewOffer({ ...newOffer, total_annual_ctc: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
                />
                <select
                  value={newOffer.offer_type}
                  onChange={(e) => setNewOffer({ ...newOffer, offer_type: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5"
                >
                  <option value="full_time">Full-Time</option>
                  <option value="internship">Internship</option>
                  <option value="internship_ppo">Internship + PPO</option>
                </select>
                <button type="submit" className="rounded bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500">
                  Add Offer
                </button>
              </form>
              <div className="space-y-1.5">
                {studentOffers.length === 0 ? (
                  <div className="text-slate-500">No offers recorded yet.</div>
                ) : (
                  studentOffers.map((o) => (
                    <div key={o.id} className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/60 px-3 py-2">
                      <span>
                        <strong>{o.company_name}</strong> ({o.job_role || o.offer_type}) • {o.normalized_lpa ?? o.total_annual_ctc ?? '—'} LPA
                      </span>
                      <select
                        value={o.offer_status}
                        onChange={async (e) => {
                          await api.updateOfferStatus(o.id, e.target.value);
                          const res = await api.listStudentOffers(offerStudent.id);
                          setStudentOffers(res.offers);
                          await loadPlacementData();
                        }}
                        className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px]"
                      >
                        <option value="received">received</option>
                        <option value="accepted">accepted</option>
                        <option value="declined">declined</option>
                        <option value="withdrawn">withdrawn</option>
                        <option value="revoked">revoked</option>
                      </select>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Tab 2: Student Database & Ingestion */}
      {tab === 'students' && (
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={studentSearch}
                onChange={(e) => setStudentSearch(e.target.value)}
                placeholder="Search by register no or name..."
                className="w-64 rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-100"
              />
              <button
                onClick={() => setShowAddStudent((v) => !v)}
                className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
              >
                <Plus className="h-3.5 w-3.5" />
                Add Student
              </button>
            </div>

            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800">
              <Upload className="h-3.5 w-3.5 text-indigo-400" />
              Import Excel / CSV
              <input
                type="file"
                accept=".xlsx,.xls,.csv"
                className="hidden"
                onChange={(e) => e.target.files?.[0] && handlePreviewImport(e.target.files[0])}
              />
            </label>
          </div>

          {importPreview && (
            <div className="rounded-lg border border-indigo-500/40 bg-slate-900 p-4 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-indigo-300">
                  Import Preview: {String(importPreview.filename)} ({String(importPreview.total_rows)} rows)
                </span>
                <div className="flex gap-2">
                  <button
                    onClick={() => {
                      setImportPreview(null);
                      setImportFile(null);
                    }}
                    className="rounded border border-slate-700 px-2.5 py-1 text-slate-300"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleConfirmImport}
                    className="rounded bg-emerald-600 px-3 py-1 font-medium text-white hover:bg-emerald-500"
                  >
                    Confirm Import
                  </button>
                </div>
              </div>
              <div className="text-slate-300 font-mono">
                Summary: {JSON.stringify(importPreview.summary)}
              </div>
            </div>
          )}

          {showAddStudent && (
            <form onSubmit={handleCreateStudent} className="grid grid-cols-2 md:grid-cols-4 gap-3 rounded-lg border border-slate-800 bg-slate-900 p-4 text-xs">
              <input
                required
                placeholder="Register Number"
                value={newStudent.register_number}
                onChange={(e) => setNewStudent({ ...newStudent, register_number: e.target.value })}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
              <input
                required
                placeholder="Student Name"
                value={newStudent.name}
                onChange={(e) => setNewStudent({ ...newStudent, name: e.target.value })}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
              <input
                placeholder="CGPA"
                value={newStudent.cgpa}
                onChange={(e) => setNewStudent({ ...newStudent, cgpa: e.target.value })}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
              <input
                placeholder="Percentage"
                value={newStudent.academic_percentage}
                onChange={(e) => setNewStudent({ ...newStudent, academic_percentage: e.target.value })}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
              <input
                placeholder="Standing Arrears"
                value={newStudent.standing_arrears}
                onChange={(e) => setNewStudent({ ...newStudent, standing_arrears: e.target.value })}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
              <input
                placeholder="Batch (e.g. 2026)"
                value={newStudent.graduation_batch}
                onChange={(e) => setNewStudent({ ...newStudent, graduation_batch: e.target.value })}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
              <input
                placeholder="Skills (comma-separated)"
                value={newStudent.technical_skills}
                onChange={(e) => setNewStudent({ ...newStudent, technical_skills: e.target.value })}
                className="col-span-2 rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
              />
              <button type="submit" className="rounded bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500">
                Save Student
              </button>
            </form>
          )}

          {conflicts.length > 0 && (
            <div className="rounded-lg border border-amber-700/50 bg-amber-950/20 p-4 space-y-2">
              <h3 className="text-xs font-semibold text-amber-300">Open Data Conflicts ({conflicts.length})</h3>
              <div className="space-y-2">
                {conflicts.map((c) => (
                  <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-900/70 px-3 py-2 text-xs">
                    <span>
                      <strong className="font-mono">{c.register_number}</strong> • {c.conflict_type} ({c.field_name}):{' '}
                      <span className="text-emerald-300">{c.existing_value}</span> vs{' '}
                      <span className="text-amber-300">{c.incoming_value}</span>
                    </span>
                    <div className="flex gap-1.5">
                      <button
                        onClick={() => handleResolveConflict(c.id, 'keep_existing')}
                        className="rounded border border-slate-700 px-2 py-1 text-[11px] hover:bg-slate-800"
                      >
                        Keep Existing
                      </button>
                      <button
                        onClick={() => handleResolveConflict(c.id, 'accept_incoming')}
                        className="rounded border border-amber-700 px-2 py-1 text-[11px] text-amber-200 hover:bg-amber-900/40"
                      >
                        Accept Incoming
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="overflow-auto rounded-lg border border-slate-800 bg-slate-900/40">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="bg-slate-900 border-b border-slate-800">
                <tr>
                  <th className="px-3 py-2">Reg No</th>
                  <th className="px-3 py-2">Name</th>
                  <th className="px-3 py-2">Dept / Sec</th>
                  <th className="px-3 py-2">CGPA / %</th>
                  <th className="px-3 py-2">Arrears</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Skills</th>
                  <th className="px-3 py-2">Evidence Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {students.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                      No student records imported yet. Use &quot;Import Excel / CSV&quot; or &quot;Add Student&quot; above.
                    </td>
                  </tr>
                ) : (
                  students.map((s) => (
                    <tr key={s.id} className="hover:bg-slate-900/60">
                      <td className="px-3 py-2 font-mono text-indigo-300">{s.register_number}</td>
                      <td className="px-3 py-2 font-medium">{s.name}</td>
                      <td className="px-3 py-2 text-slate-400">
                        {s.department || '—'} / {s.section || '—'}
                      </td>
                      <td className="px-3 py-2">
                        {s.cgpa ?? '—'} / {s.academic_percentage != null ? `${s.academic_percentage}%` : '—'}
                      </td>
                      <td className="px-3 py-2">{s.standing_arrears ?? '—'}</td>
                      <td className="px-3 py-2">{s.placement_status}</td>
                      <td className="px-3 py-2 max-w-xs truncate text-slate-400">
                        {(s.technical_skills || []).join(', ') || '—'}
                      </td>
                      <td className="px-3 py-2 flex items-center gap-2">
                        <button
                          onClick={() => openStudentOffers(s)}
                          className="rounded border border-slate-700 px-2 py-1 text-[11px] hover:bg-slate-800"
                        >
                          Offers
                        </button>
                        <label className="cursor-pointer rounded border border-slate-700 px-2 py-1 text-[11px] hover:bg-slate-800">
                          Resume
                          <input
                            type="file"
                            accept=".pdf,.docx,.txt,.md"
                            className="hidden"
                            onChange={(e) => e.target.files?.[0] && handleResumeUpload(s.id, e.target.files[0])}
                          />
                        </label>
                        {s.github_username && (
                          <button
                            onClick={() => handleGithubInspect(s.id)}
                            className="inline-flex items-center gap-1 rounded border border-slate-700 px-2 py-1 text-[11px] hover:bg-slate-800"
                          >
                            <Github className="h-3 w-3" />
                            Sync
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {offerStudent && (
            <div className="rounded-lg border border-indigo-500/40 bg-slate-900 p-4 text-xs space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-indigo-300">
                  Placement History: {offerStudent.name} ({offerStudent.register_number}) — Status: {offerStudent.placement_status}
                </span>
                <button onClick={() => setOfferStudent(null)} className="text-slate-400 hover:text-white">×</button>
              </div>
              <form onSubmit={handleAddOffer} className="grid grid-cols-2 md:grid-cols-5 gap-2">
                <input
                  required
                  placeholder="Company Name"
                  value={newOffer.company_name}
                  onChange={(e) => setNewOffer({ ...newOffer, company_name: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
                />
                <input
                  placeholder="Role"
                  value={newOffer.job_role}
                  onChange={(e) => setNewOffer({ ...newOffer, job_role: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
                />
                <input
                  placeholder="CTC (LPA)"
                  value={newOffer.total_annual_ctc}
                  onChange={(e) => setNewOffer({ ...newOffer, total_annual_ctc: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
                />
                <select
                  value={newOffer.offer_type}
                  onChange={(e) => setNewOffer({ ...newOffer, offer_type: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5"
                >
                  <option value="full_time">Full-Time</option>
                  <option value="internship">Internship</option>
                  <option value="internship_ppo">Internship + PPO</option>
                </select>
                <button type="submit" className="rounded bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500">
                  Add Offer
                </button>
              </form>
              <div className="space-y-1.5">
                {studentOffers.length === 0 ? (
                  <div className="text-slate-500">No offers recorded yet.</div>
                ) : (
                  studentOffers.map((o) => (
                    <div key={o.id} className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/60 px-3 py-2">
                      <span>
                        <strong>{o.company_name}</strong> ({o.job_role || o.offer_type}) • {o.normalized_lpa ?? o.total_annual_ctc ?? '—'} LPA
                      </span>
                      <select
                        value={o.offer_status}
                        onChange={async (e) => {
                          await api.updateOfferStatus(o.id, e.target.value);
                          const res = await api.listStudentOffers(offerStudent.id);
                          setStudentOffers(res.offers);
                          await loadPlacementData();
                        }}
                        className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px]"
                      >
                        <option value="received">received</option>
                        <option value="accepted">accepted</option>
                        <option value="declined">declined</option>
                        <option value="withdrawn">withdrawn</option>
                        <option value="revoked">revoked</option>
                      </select>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Tab 3: Company Requirements */}
      {tab === 'company' && (
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          <form onSubmit={handleAnalyzeJd} className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 space-y-3 text-xs">
            <h2 className="font-semibold text-slate-200">Analyze Company Job Description or Recruitment Message</h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label htmlFor="jd-company" className="block text-[11px] font-medium text-slate-300 mb-1">
                  Company Name (optional — auto-extracted if omitted)
                </label>
                <input
                  id="jd-company"
                  placeholder="e.g. Acme Tech"
                  value={jdCompany}
                  onChange={(e) => setJdCompany(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5"
                />
              </div>
              <div>
                <label htmlFor="jd-role" className="block text-[11px] font-medium text-slate-300 mb-1">
                  Job Role (optional)
                </label>
                <input
                  id="jd-role"
                  placeholder="e.g. Software Engineer"
                  value={jdRole}
                  onChange={(e) => setJdRole(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5"
                />
              </div>
              <div>
                <label htmlFor="jd-files" className="block text-[11px] font-medium text-slate-300 mb-1">
                  Upload Documents / Screenshots (PDF, DOCX, TXT, PNG/JPG)
                </label>
                <input
                  id="jd-files"
                  type="file"
                  multiple
                  accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.webp"
                  onChange={(e) => setJdFiles(Array.from(e.target.files || []))}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px]"
                />
              </div>
            </div>
            <div>
              <label htmlFor="jd-raw-text" className="block text-[11px] font-medium text-slate-300 mb-1">
                Communication Text * (paste WhatsApp message, email, or JD if no file uploaded)
              </label>
              <textarea
                id="jd-raw-text"
                rows={4}
                value={jdText}
                onChange={(e) => setJdText(e.target.value)}
                placeholder="Paste company JD, WhatsApp message, or email here..."
                className="w-full rounded border border-slate-700 bg-slate-950 p-3"
              />
            </div>
            <button type="submit" className="rounded-md bg-indigo-600 px-4 py-1.5 font-medium text-white hover:bg-indigo-500">
              Extract Requirements
            </button>
          </form>

          <div className="space-y-3">
            {companyReqs.map((r) => (
              <div key={r.id} className="rounded-lg border border-slate-800 bg-slate-900/50 p-4 text-xs space-y-2">
                <div className="flex items-center justify-between">
                  <div>
                    <span className="font-semibold text-slate-100">{r.company_name}</span> —{' '}
                    <span className="text-indigo-300">{r.role}</span>
                  </div>
                  <button
                    onClick={() => handleEvaluateJd(r.id)}
                    className="rounded-md bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500"
                  >
                    Evaluate Eligible Students
                  </button>
                </div>
                <div className="text-slate-400">
                  Min CGPA: {r.min_cgpa ?? '—'} • Min %: {r.min_percentage ?? '—'} • Max Arrears:{' '}
                  {r.max_standing_arrears ?? '—'} • Batch: {r.graduation_batch || '—'} • Package:{' '}
                  {r.compensation_raw || (r.compensation_min_lpa != null ? `${r.compensation_min_lpa} LPA` : '—')} • Placed Allowed:{' '}
                  {r.placed_students_allowed === false ? 'No (Unplaced Only)' : r.placed_students_allowed === true ? 'Yes' : 'Unspecified'}
                </div>
                <div className="text-slate-300">
                  Mandatory Skills: {(r.mandatory_skills || []).join(', ') || 'None specified'} | Preferred:{' '}
                  {(r.preferred_skills || []).join(', ') || 'None'}
                </div>
                {r.administrative_notes && r.administrative_notes.length > 0 && (
                  <div className="text-[11px] text-slate-400">
                    Admin / Deadlines: {r.administrative_notes.join(' | ')}
                  </div>
                )}
                {r.conflicts && r.conflicts.length > 0 && (
                  <div className="text-[11px] text-amber-300">
                    Conflicts: {r.conflicts.join(' | ')}
                  </div>
                )}
              </div>
            ))}
          </div>

          {offerStudent && (
            <div className="rounded-lg border border-indigo-500/40 bg-slate-900 p-4 text-xs space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-indigo-300">
                  Placement History: {offerStudent.name} ({offerStudent.register_number}) — Status: {offerStudent.placement_status}
                </span>
                <button onClick={() => setOfferStudent(null)} className="text-slate-400 hover:text-white">×</button>
              </div>
              <form onSubmit={handleAddOffer} className="grid grid-cols-2 md:grid-cols-5 gap-2">
                <input
                  required
                  placeholder="Company Name"
                  value={newOffer.company_name}
                  onChange={(e) => setNewOffer({ ...newOffer, company_name: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
                />
                <input
                  placeholder="Role"
                  value={newOffer.job_role}
                  onChange={(e) => setNewOffer({ ...newOffer, job_role: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
                />
                <input
                  placeholder="CTC (LPA)"
                  value={newOffer.total_annual_ctc}
                  onChange={(e) => setNewOffer({ ...newOffer, total_annual_ctc: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5"
                />
                <select
                  value={newOffer.offer_type}
                  onChange={(e) => setNewOffer({ ...newOffer, offer_type: e.target.value })}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5"
                >
                  <option value="full_time">Full-Time</option>
                  <option value="internship">Internship</option>
                  <option value="internship_ppo">Internship + PPO</option>
                </select>
                <button type="submit" className="rounded bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-500">
                  Add Offer
                </button>
              </form>
              <div className="space-y-1.5">
                {studentOffers.length === 0 ? (
                  <div className="text-slate-500">No offers recorded yet.</div>
                ) : (
                  studentOffers.map((o) => (
                    <div key={o.id} className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/60 px-3 py-2">
                      <span>
                        <strong>{o.company_name}</strong> ({o.job_role || o.offer_type}) • {o.normalized_lpa ?? o.total_annual_ctc ?? '—'} LPA
                      </span>
                      <select
                        value={o.offer_status}
                        onChange={async (e) => {
                          await api.updateOfferStatus(o.id, e.target.value);
                          const res = await api.listStudentOffers(offerStudent.id);
                          setStudentOffers(res.offers);
                          await loadPlacementData();
                        }}
                        className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px]"
                      >
                        <option value="received">received</option>
                        <option value="accepted">accepted</option>
                        <option value="declined">declined</option>
                        <option value="withdrawn">withdrawn</option>
                        <option value="revoked">revoked</option>
                      </select>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Tab 4: Generated Reports */}
      {tab === 'reports' && (
        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {reports.length === 0 ? (
            <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-8 text-center text-xs text-slate-500">
              No exported placement reports yet.
            </div>
          ) : (
            reports.map((rep) => (
              <div key={rep.id} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/50 p-4 text-xs">
                <div>
                  <div className="font-semibold text-slate-100">{rep.title}</div>
                  <div className="text-slate-400">
                    Format: {rep.export_format.toUpperCase()} • Rows: {rep.row_count} • Columns:{' '}
                    {rep.columns.join(', ')}
                  </div>
                </div>
                <button
                  onClick={async () => {
                    const res = await api.rerunPlacementReport(rep.id);
                    setDataset(res.rerun_result);
                    setTab('agent');
                  }}
                  className="inline-flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1.5 hover:bg-slate-800"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Rerun
                </button>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
};
