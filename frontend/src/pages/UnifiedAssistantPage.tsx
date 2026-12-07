import React, { useEffect, useRef, useState } from 'react';
import {
  Bot,
  Send,
  RotateCcw,
  Wrench,
  Loader2,
  Download,
  CalendarDays,
  Briefcase,
  Sparkles,
} from 'lucide-react';
import { api } from '../services/api';
import { MarkdownContent } from '../components/MarkdownContent';
import type {
  Department,
  NavPage,
  OrchestratorAgentInfo,
  OrchestratorMode,
  PlacementDataset,
  ToolExecutionSummary,
} from '../types';

interface UnifiedMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  handled_by_name?: string;
  handled_by_agent?: string;
  routing_reason?: string;
  tool_executions?: ToolExecutionSummary[];
  placement_dataset?: PlacementDataset | null;
  timestamp: string;
}

interface UnifiedAssistantPageProps {
  departments: Department[];
  aiAvailable: boolean;
  onNavigate: (page: NavPage) => void;
  onTimetableChanged: () => void;
}

const UNIFIED_EXAMPLES = [
  'Show Mrs. Ruba’s complete faculty timetable across all semesters.',
  'Find unplaced students with CGPA >= 7.5 and no standing arrears.',
  'Find a common one-hour meeting slot for all department faculty on Wednesday.',
  'Evaluate students against the latest uploaded company JD.',
];

export const UnifiedAssistantPage: React.FC<UnifiedAssistantPageProps> = ({
  departments,
  aiAvailable,
  onNavigate,
  onTimetableChanged,
}) => {
  const [mode, setMode] = useState<OrchestratorMode>('auto');
  const [sessionId, setSessionId] = useState(() =>
    typeof crypto !== 'undefined' && crypto.randomUUID ? `orch-${crypto.randomUUID()}` : `orch-${Date.now()}`,
  );
  const [agents, setAgents] = useState<OrchestratorAgentInfo[]>([]);
  const [messages, setMessages] = useState<UnifiedMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.listOrchestratorAgents().then((res) => setAgents(res.agents)).catch(() => {});
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const handleSend = async (promptText?: string) => {
    const text = (promptText ?? input).trim();
    if (!text || sending) return;
    setInput('');

    setMessages((prev) => [
      ...prev,
      {
        id: `u-${Date.now()}`,
        role: 'user',
        content: text,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      },
    ]);
    setSending(true);

    try {
      const res = await api.orchestratorChat({
        session_id: sessionId,
        message: text,
        mode,
        active_department_id: departments[0]?.id ?? null,
      });
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: res.reply,
          handled_by_agent: res.handled_by_agent,
          handled_by_name: res.handled_by_name,
          routing_reason: res.routing_reason,
          tool_executions: res.tool_executions,
          placement_dataset: res.placement_dataset,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ]);
      if (res.timetable_changed) {
        onTimetableChanged();
      }
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: 'assistant',
          content: err instanceof Error ? err.message : 'Orchestrator request failed.',
          handled_by_name: 'Central Orchestrator',
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleReset = async () => {
    await api.resetOrchestrator(sessionId);
    const nextSid =
      typeof crypto !== 'undefined' && crypto.randomUUID ? `orch-${crypto.randomUUID()}` : `orch-${Date.now()}`;
    setSessionId(nextSid);
    setMessages([]);
  };

  return (
    <div className="flex h-full flex-col bg-slate-950 text-slate-100">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 bg-slate-900/70 px-5 py-3">
        <div>
          <h1 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
            <Bot className="h-4 w-4 text-indigo-400" />
            Unified Campus Assistant
          </h1>
          <p className="text-[11px] text-slate-400">
            Central Orchestrator •{' '}
            {agents.map((a) => `${a.name}: ${a.available ? 'Ready' : a.status_note}`).join(' • ') ||
              `AI: ${aiAvailable ? 'Ready' : 'Deterministic mode'}`}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-md border border-slate-800 bg-slate-900 p-0.5 text-xs">
            {(
              [
                ['auto', 'Auto', Sparkles],
                ['timetable', 'Timetable', CalendarDays],
                ['placement', 'Placement', Briefcase],
              ] as const
            ).map(([id, label, Icon]) => (
              <button
                key={id}
                onClick={() => setMode(id)}
                className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium transition-colors ${
                  mode === id ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-slate-100'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </button>
            ))}
          </div>

          <button
            onClick={() => onNavigate('workspace')}
            className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Timetable Workspace
          </button>
          <button
            onClick={() => onNavigate('placement')}
            className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            Placement Workspace
          </button>
          <button
            onClick={handleReset}
            className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            <RotateCcw className="h-3 w-3" />
            New Chat
          </button>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto p-5 max-w-4xl w-full mx-auto space-y-4">
        {messages.length === 0 ? (
          <div className="space-y-4 pt-4">
            <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-4 text-xs text-slate-300 leading-relaxed">
              Ask any scheduling or placement question in <strong>Auto</strong> mode and the Central Orchestrator will route it to the <strong>Timetable Agent</strong> or <strong>Placement Agent</strong> while keeping their databases and contexts strictly isolated.
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              {UNIFIED_EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  onClick={() => handleSend(ex)}
                  className="rounded-md border border-slate-800 bg-slate-900/40 p-3 text-left text-xs text-slate-300 hover:border-indigo-500/50 hover:bg-slate-900"
                >
                  {ex}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <div key={m.id} className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
              {m.role === 'assistant' && m.handled_by_name && (
                <div className="mb-1 flex items-center gap-2 text-[11px] text-indigo-300">
                  <span className="rounded bg-indigo-950/60 border border-indigo-500/30 px-2 py-0.5 font-medium">
                    Handled by {m.handled_by_name}
                  </span>
                  {m.routing_reason && <span className="text-slate-500">{m.routing_reason}</span>}
                </div>
              )}
              <div
                className={`max-w-[92%] rounded-lg px-4 py-3 text-xs ${
                  m.role === 'user'
                    ? 'whitespace-pre-wrap bg-indigo-600/25 border border-indigo-500/30 text-slate-100'
                    : 'bg-slate-900 border border-slate-800 text-slate-200'
                }`}
              >
                {m.tool_executions && m.tool_executions.length > 0 && (
                  <details className="mb-2.5 rounded border border-slate-800 bg-slate-950/50 px-2.5 py-1.5 text-[11px] text-slate-400">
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

                {m.placement_dataset && m.placement_dataset.rows.length > 0 && (
                  <div className="mt-3 flex items-center justify-between border-t border-slate-800 pt-2 text-[11px]">
                    <span className="text-slate-400">
                      Validated dataset ready ({m.placement_dataset.rows.length} rows)
                    </span>
                    <div className="flex gap-2">
                      <button
                        onClick={() => api.exportPlacementDataset(sessionId, 'xlsx')}
                        className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200 hover:bg-slate-800"
                      >
                        <Download className="h-3 w-3" />
                        Excel
                      </button>
                      <button
                        onClick={() => api.exportPlacementDataset(sessionId, 'csv')}
                        className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-200 hover:bg-slate-800"
                      >
                        <Download className="h-3 w-3" />
                        CSV
                      </button>
                    </div>
                  </div>
                )}
              </div>
              <span className="mt-1 text-[10px] text-slate-500">{m.timestamp}</span>
            </div>
          ))
        )}
        {sending && (
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-400" />
            <span>Orchestrator routing &amp; executing...</span>
          </div>
        )}
        <div ref={chatEndRef} />
      </div>

      <div className="border-t border-slate-800 bg-slate-900/40 p-3">
        <div className="max-w-4xl mx-auto flex items-end gap-2">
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
            placeholder={`Ask in ${mode.toUpperCase()} mode (timetable, placement, company JD, or workload)...`}
            className="flex-1 resize-none rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
          />
          <button
            onClick={() => handleSend()}
            disabled={sending || !input.trim()}
            className="rounded-md bg-indigo-600 p-2.5 text-white hover:bg-indigo-500 disabled:opacity-40"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
};
