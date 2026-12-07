import React from 'react';
import {
  Bot,
  Sparkles,
  CalendarDays,
  PanelLeftClose,
  PanelLeftOpen,
  BarChart3,
  CalendarClock,
  Briefcase,
  LogOut,
} from 'lucide-react';
import type { NavPage } from '../types';

interface SidebarProps {
  activePage: NavPage;
  onSelectPage: (page: NavPage) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  showLogout?: boolean;
  onLogout?: () => void;
}

const NAV_ITEMS: { id: NavPage; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'assistant', label: 'Unified Assistant', icon: Bot },
  { id: 'workspace', label: 'Timetable AI', icon: Sparkles },
  { id: 'timetables', label: 'Timetables', icon: CalendarDays },
  { id: 'meetings', label: 'Meetings', icon: CalendarClock },
  { id: 'workload', label: 'Faculty Workload', icon: BarChart3 },
  { id: 'placement', label: 'Placement AI', icon: Briefcase },
];

export const Sidebar: React.FC<SidebarProps> = ({
  activePage,
  onSelectPage,
  collapsed,
  onToggleCollapse,
  showLogout,
  onLogout,
}) => {
  return (
    <aside
      className={`flex flex-col border-r border-slate-800 bg-slate-900/90 transition-all duration-200 shrink-0 ${
        collapsed ? 'w-16' : 'w-56'
      }`}
    >
      <div className="flex h-14 items-center justify-between border-b border-slate-800 px-3">
        {!collapsed && (
          <div className="flex items-center gap-2 overflow-hidden">
            <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-indigo-600 text-xs font-bold text-white">
              CA
            </div>
            <div className="truncate">
              <div className="text-sm font-semibold text-slate-100 leading-tight">Chronos</div>
              <div className="text-[11px] text-slate-400 leading-tight">Academic Scheduler</div>
            </div>
          </div>
        )}
        <button
          onClick={onToggleCollapse}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          className="rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100 transition-colors mx-auto"
        >
          {collapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
        </button>
      </div>

      <nav className="flex-1 space-y-1 p-2 overflow-y-auto">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activePage === item.id;
          return (
            <button
              key={item.id}
              onClick={() => onSelectPage(item.id)}
              title={collapsed ? item.label : undefined}
              className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-sm font-medium transition-colors ${
                active
                  ? 'bg-indigo-600/20 text-indigo-300 border border-indigo-500/30'
                  : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100 border border-transparent'
              }`}
            >
              <Icon className={`h-4 w-4 shrink-0 ${active ? 'text-indigo-400' : 'text-slate-400'}`} />
              {!collapsed && <span className="truncate">{item.label}</span>}
            </button>
          );
        })}
      </nav>

      {showLogout && onLogout && (
        <div className="border-t border-slate-800 p-2">
          <button
            type="button"
            onClick={onLogout}
            title={collapsed ? 'Sign Out' : undefined}
            className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-xs font-medium text-slate-400 hover:bg-slate-800/70 hover:text-slate-100 transition-colors"
          >
            <LogOut className="h-4 w-4 shrink-0" />
            {!collapsed && <span>Sign Out</span>}
          </button>
        </div>
      )}

      {!collapsed && (
        <div className="border-t border-slate-800 p-3 text-[11px] text-slate-500">
          Velammal Engineering College • CSE(CS)
        </div>
      )}
    </aside>
  );
};
