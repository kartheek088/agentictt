import React, { useEffect, useRef, useState } from 'react';
import {
  Send,
  Plus,
  Sparkles,
  Download,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  Maximize2,
  Minimize2,
  X,
  Wrench,
  Loader2,
  Info,
} from 'lucide-react';
import { api } from '../services/api';
import { TimetableGrid } from '../components/TimetableGrid';
import { MarkdownContent } from '../components/MarkdownContent';
import type {
  AcademicConfig,
  Allocation,
  AppContextData,
  ChatMessage,
  Section,
  Timetable,
  TimetableSummary,
} from '../types';

interface WorkspacePageProps {
  context: AppContextData | null;
  sections: Section[];
  config: AcademicConfig | null;
  activeTimetable: Timetable | null;
  timetablesList: TimetableSummary[];
  onTimetableUpdated: (timetableId?: number) => Promise<void>;
}

const EXAMPLE_PROMPTS = [
  'Generate timetables for all three CSE Cyber Security batches.',
  'Show Mrs. Ruba\'s complete faculty timetable across all semesters.',
  'Avoid consecutive theory classes for all faculty, but allow extended laboratory sessions.',
  'Find a common one-hour meeting slot for all department faculty on Wednesday.',
  'Show the discrepancies between the workload spreadsheet and timetable PDFs.',
  'Export the active timetable in the college Excel format.',
];

function createConversationId(): string {
  return `conv_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

export const WorkspacePage: React.FC<WorkspacePageProps> = ({
  context,
  sections,
  config,
  activeTimetable,
  timetablesList,
  onTimetableUpdated,
}) => {
  const [conversationId, setConversationId] = useState<string>(() => createConversationId());
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [selectedSectionId, setSelectedSectionId] = useState<number | null>(null);
  const [selectedSession, setSelectedSession] = useState<Allocation | null>(null);
  const [expandedTimetable, setExpandedTimetable] = useState(false);
  const [showContextPanel, setShowContextPanel] = useState(true);
  const [actionError, setActionError] = useState<string | null>(null);

  const chatEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (sections.length > 0 && selectedSectionId === null) {
      const preferred = context?.active_section_ids?.[0] || sections[0].id;
      setSelectedSectionId(preferred);
    }
  }, [sections, context, selectedSectionId]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const handleNewConversation = () => {
    setConversationId(createConversationId());
    setMessages([]);
    setSelectedSession(null);
    setActionError(null);
  };

  const handleSend = async (promptText?: string) => {
    const text = (promptText ?? input).trim();
    if (!text || sending) return;

    const userMsg: ChatMessage = {
      id: `u_${Date.now()}`,
      role: 'user',
      content: text,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };
    setMessages((prev) => [...prev, userMsg]);
    if (!promptText) setInput('');
    setSending(true);
    setActionError(null);

    try {
      const res = await api.sendChat({
        conversation_id: conversationId,
        message: text,
        active_department_id: context?.active_department_id,
        active_section_ids: selectedSectionId ? [selectedSectionId] : context?.active_section_ids,
        selected_session: selectedSession,
      });

      const assistantMsg: ChatMessage = {
        id: `a_${Date.now()}`,
        role: 'assistant',
        content: res.reply,
        tool_executions: res.tool_executions,
        error: res.error,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, assistantMsg]);

      if (res.timetable_changed && res.timetable_id) {
        await onTimetableUpdated(res.timetable_id);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to communicate with AI assistant';
      setMessages((prev) => [
        ...prev,
        {
          id: `e_${Date.now()}`,
          role: 'assistant',
          content: msg,
          error: msg,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleManualGenerate = async () => {
    setGenerating(true);
    setActionError(null);
    try {
      const res = await api.generateTimetable({
        section_ids: sections.map((s) => s.id),
        notes: 'Manual generation from AI Workspace',
      });
      if (res.timetable) {
        await onTimetableUpdated(res.timetable.id);
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Generation failed');
    } finally {
      setGenerating(false);
    }
  };

  const handleVersionChange = async (ttId: number) => {
    try {
      await api.activateTimetable(ttId);
      await onTimetableUpdated(ttId);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Failed to switch version');
    }
  };

  const selectedSectionObj = sections.find((s) => s.id === selectedSectionId) || null;
  const filteredAllocations = (activeTimetable?.allocations || []).filter(
    (a) => selectedSectionId === null || a.section_id === selectedSectionId
  );

  const isValid = activeTimetable?.validation_status === 'valid';

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* Top workspace bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/50 px-5 py-3">
        <div>
          <h1 className="text-base font-semibold text-slate-100">
            Academic Scheduling Workspace
          </h1>
          <div className="flex items-center gap-3 text-xs text-slate-400 mt-0.5">
            <span>Dept: {context?.active_department_name || 'CSE'}</span>
            <span>•</span>
            <span>
              AI:{' '}
              {context?.ai_available ? (
                <span className="text-emerald-400">{context.gemini_model}</span>
              ) : (
                <span className="text-amber-400">Unavailable (API key not set)</span>
              )}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={handleManualGenerate}
            disabled={generating}
            className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50 transition-colors"
          >
            {generating ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            {generating ? 'Solving...' : 'Generate All Sections'}
          </button>
        </div>
      </div>

      {/* Main Split Panel */}
      <div className="flex flex-1 flex-col lg:flex-row overflow-hidden min-h-0">
        {/* Left: AI Assistant */}
        {!expandedTimetable && (
          <div className="flex w-full lg:w-[34%] xl:w-[33%] min-h-[260px] lg:min-h-0 flex-col border-b lg:border-b-0 lg:border-r border-slate-800 bg-slate-950/60">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2.5">
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
                <Sparkles className="h-3.5 w-3.5 text-indigo-400" />
                <span>Scheduling Assistant</span>
              </div>
              <button
                onClick={handleNewConversation}
                className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800 transition-colors"
              >
                <Plus className="h-3 w-3" />
                New Chat
              </button>
            </div>

            {!context?.ai_available && (
              <div className="mx-3 mt-3 rounded-md border border-amber-700/50 bg-amber-950/30 px-3 py-2 text-xs text-amber-200">
                AI Assistant is unavailable because no API key (<code className="font-mono">OPENROUTER_API_KEY</code> or <code className="font-mono">GOOGLE_API_KEY</code>) is configured in <code className="font-mono">.env</code>. Manual timetable generation, validation, and Excel export remain fully operational.
              </div>
            )}

            {/* Chat history */}
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {messages.length === 0 ? (
                <div className="space-y-4 pt-2">
                  <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3.5 text-xs text-slate-300 leading-relaxed">
                    Ask me to generate timetables, apply constraints, move classes, handle faculty unavailability, check conflicts, or export to Excel.
                  </div>
                  <div>
                    <div className="text-[11px] font-medium uppercase tracking-wider text-slate-500 mb-2">
                      Example Prompts
                    </div>
                    <div className="space-y-1.5">
                      {EXAMPLE_PROMPTS.map((p) => (
                        <button
                          key={p}
                          onClick={() => handleSend(p)}
                          disabled={sending}
                          className="block w-full rounded-md border border-slate-800 bg-slate-900/40 px-3 py-2 text-left text-xs text-slate-300 hover:border-indigo-500/50 hover:bg-slate-900 transition-colors"
                        >
                          {p}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              ) : (
                messages.map((m) => (
                  <div
                    key={m.id}
                    className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}
                  >
                    <div
                      className={`max-w-[94%] rounded-lg px-3.5 py-2.5 text-xs leading-relaxed ${
                        m.role === 'user'
                          ? 'whitespace-pre-wrap bg-indigo-600/25 border border-indigo-500/30 text-slate-100'
                          : m.error
                          ? 'bg-rose-950/40 border border-rose-800/50 text-rose-200'
                          : 'bg-slate-900 border border-slate-800 text-slate-200'
                      }`}
                    >
                      {m.tool_executions && m.tool_executions.length > 0 && (
                        <details className="mb-2.5 rounded border border-slate-800/80 bg-slate-950/50 px-2.5 py-1.5 text-[11px] text-slate-400">
                          <summary className="cursor-pointer select-none flex items-center gap-1.5 text-slate-300 hover:text-white">
                            <Wrench
                              className={`h-3 w-3 shrink-0 ${
                                m.tool_executions.every((te) => te.status === 'success')
                                  ? 'text-emerald-400'
                                  : 'text-amber-400'
                              }`}
                            />
                            <span>
                              Used {m.tool_executions.length} tool{m.tool_executions.length > 1 ? 's' : ''}:{' '}
                              <span className="font-mono text-slate-400">
                                {m.tool_executions.map((te) => te.tool_name).join(', ')}
                              </span>
                            </span>
                          </summary>
                          <div className="mt-2 space-y-1.5 border-t border-slate-800/80 pt-1.5">
                            {m.tool_executions.map((te, idx) => (
                              <div key={`${te.tool_name}-${idx}`} className="flex items-start gap-1.5">
                                <Wrench
                                  className={`h-3 w-3 mt-0.5 shrink-0 ${
                                    te.status === 'success' ? 'text-emerald-400' : 'text-rose-400'
                                  }`}
                                />
                                <span className="break-all">
                                  <span className="font-mono text-slate-300">{te.tool_name}</span>:{' '}
                                  {te.summary}
                                </span>
                              </div>
                            ))}
                          </div>
                        </details>
                      )}
                      {m.role === 'assistant' && !m.error ? (
                        <MarkdownContent content={m.content} />
                      ) : (
                        m.content
                      )}
                    </div>
                    <span className="mt-1 text-[10px] text-slate-500">{m.timestamp}</span>
                  </div>
                ))
              )}

              {sending && (
                <div className="flex items-center gap-2 text-xs text-slate-400">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-400" />
                  <span>Agent executing tools...</span>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            {/* Selected session chip + input */}
            <div className="border-t border-slate-800 bg-slate-900/40 p-3 space-y-2">
              {selectedSession && (
                <div className="flex items-center justify-between rounded border border-indigo-500/30 bg-indigo-950/30 px-2.5 py-1 text-[11px] text-indigo-200">
                  <span className="truncate">
                    Context: {selectedSession.section_name} • {selectedSession.subject_code} ({selectedSession.day} P{selectedSession.start_period})
                  </span>
                  <button
                    onClick={() => setSelectedSession(null)}
                    className="ml-2 text-indigo-300 hover:text-white"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </div>
              )}

              <div className="flex items-end gap-2">
                <textarea
                  rows={2}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      handleSend();
                    }
                  }}
                  placeholder="Ask to generate, modify, validate, or query timetables..."
                  className="flex-1 resize-none rounded-md border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
                <button
                  onClick={() => handleSend()}
                  disabled={sending || !input.trim()}
                  aria-label="Send message"
                  className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-indigo-600 text-white hover:bg-indigo-500 disabled:opacity-40 transition-colors"
                >
                  <Send className="h-4 w-4" />
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Right: Live Timetable */}
        <div className="flex flex-1 min-w-0 flex-col overflow-hidden bg-slate-950 p-4">
          {/* Controls bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={selectedSectionId ?? ''}
                onChange={(e) => setSelectedSectionId(Number(e.target.value))}
                className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
              >
                {sections.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} (Sem {s.semester})
                  </option>
                ))}
              </select>

              {timetablesList.length > 0 && (
                <select
                  value={activeTimetable?.id ?? ''}
                  onChange={(e) => handleVersionChange(Number(e.target.value))}
                  className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
                >
                  {timetablesList.map((tt) => (
                    <option key={tt.id} value={tt.id}>
                      v{tt.version} ({tt.status})
                    </option>
                  ))}
                </select>
              )}

              {activeTimetable && (
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium border ${
                    isValid
                      ? 'bg-emerald-950/50 border-emerald-700/50 text-emerald-300'
                      : 'bg-rose-950/50 border-rose-700/50 text-rose-300'
                  }`}
                >
                  {isValid ? (
                    <CheckCircle2 className="h-3 w-3" />
                  ) : (
                    <AlertTriangle className="h-3 w-3" />
                  )}
                  {isValid
                    ? 'Validated (0 conflicts)'
                    : `Invalid (${activeTimetable.validation_report?.violation_count || 0} issues)`}
                </span>
              )}
            </div>

            <div className="flex items-center gap-2">
              {activeTimetable && (
                <>
                  <a
                    href={api.getExportUrl(activeTimetable.id, selectedSectionId)}
                    download
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 transition-colors"
                  >
                    <Download className="h-3.5 w-3.5" />
                    Download Class (.xlsx)
                  </a>
                  <a
                    href={api.getExportUrl(activeTimetable.id)}
                    download
                    className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800 transition-colors"
                  >
                    All Classes
                  </a>
                </>
              )}
              <button
                onClick={() => setExpandedTimetable((v) => !v)}
                aria-pressed={expandedTimetable}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 transition-colors"
              >
                {expandedTimetable ? (
                  <>
                    <Minimize2 className="h-3.5 w-3.5" />
                    <span>Show assistant</span>
                  </>
                ) : (
                  <>
                    <Maximize2 className="h-3.5 w-3.5" />
                    <span>Full timetable</span>
                  </>
                )}
              </button>
            </div>
          </div>

          {actionError && (
            <div className="mb-3 rounded-md border border-rose-800/60 bg-rose-950/40 px-3 py-2 text-xs text-rose-200">
              {actionError}
            </div>
          )}

          {/* Generation Context & Scheduling Decisions Panel */}
          {activeTimetable && (
            <div className="mb-3 rounded-lg border border-slate-800 bg-slate-900/60 px-3.5 py-2 text-[11px] text-slate-300">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="font-semibold text-slate-200">Generation Context</span>
                  <span>
                    Mode:{' '}
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-indigo-300">
                      {activeTimetable.generation_context?.generation_mode ||
                        (activeTimetable.is_baseline_imported ? 'imported_baseline' : 'standard')}
                    </span>
                  </span>
                  <span>
                    Profile:{' '}
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-emerald-300">
                      {activeTimetable.generation_context?.optimization_profile || 'balanced_workload'}
                    </span>
                  </span>
                  <span>
                    Constraints:{' '}
                    <span className="text-slate-100">
                      {activeTimetable.generation_context?.applied_constraints?.length ?? 0}
                    </span>
                  </span>
                  <span>
                    Meetings:{' '}
                    <span className="text-slate-100">
                      {activeTimetable.generation_context?.scheduled_meetings?.length ?? 0}
                    </span>
                  </span>
                  <span>
                    Hard/Soft:{' '}
                    <span className="text-slate-100">
                      {activeTimetable.validation_report?.hard_violation_count ?? 0}/
                      {activeTimetable.validation_report?.soft_violation_count ?? 0}
                    </span>
                  </span>
                </div>
                <button
                  onClick={() => setShowContextPanel((v) => !v)}
                  className="text-slate-400 hover:text-slate-200 underline"
                >
                  {showContextPanel ? 'Hide details' : 'Show details'}
                </button>
              </div>
              {showContextPanel && (activeTimetable.validation_report?.assumptions?.length ?? 0) > 0 && (
                <div className="mt-1.5 border-t border-slate-800/80 pt-1.5 text-slate-400">
                  <span className="font-medium text-slate-300">Assumptions: </span>
                  {activeTimetable.validation_report.assumptions?.join(' • ')}
                </div>
              )}
            </div>
          )}

          {/* Grid */}
          <div className="flex-1 overflow-y-auto">
            {activeTimetable ? (
              <TimetableGrid
                allocations={filteredAllocations}
                config={config}
                periodsPerDay={selectedSectionObj?.periods_per_day}
                selectedSession={selectedSession}
                onSelectSession={setSelectedSession}
              />
            ) : (
              <div className="flex h-64 flex-col items-center justify-center rounded-lg border border-dashed border-slate-800 bg-slate-900/30 text-center p-6">
                <p className="text-sm font-medium text-slate-300">No timetable generated yet</p>
                <p className="mt-1 text-xs text-slate-500">
                  Click "Generate All Sections" above or ask the AI Assistant to create a timetable.
                </p>
              </div>
            )}
          </div>

          {/* Session details bar */}
          {selectedSession && (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/80 px-4 py-2.5 text-xs">
              <div className="flex items-center gap-2 text-slate-200">
                <Info className="h-4 w-4 text-indigo-400 shrink-0" />
                <span className="font-semibold">
                  {selectedSession.subject_code} — {selectedSession.subject_name}
                </span>
                <span className="text-slate-400">
                  • {selectedSession.section_name} • {selectedSession.faculty_name} • Room{' '}
                  {selectedSession.room_name} • {selectedSession.day} P{selectedSession.start_period}
                  {selectedSession.duration > 1
                    ? `–P${selectedSession.start_period + selectedSession.duration - 1}`
                    : ''}
                </span>
              </div>
              <button
                onClick={() => setSelectedSession(null)}
                className="text-slate-400 hover:text-slate-200"
              >
                Clear
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
