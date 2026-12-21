import React, { useState } from "react";
import { ChevronLeft, ChevronRight, ShieldCheck, Settings, Bell } from "lucide-react";

export interface NavItem {
  id: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  badgeColor: string; // e.g. "bg-indigo-500/20 text-indigo-300"
  activeBadgeColor: string; // e.g. "bg-indigo-600 text-white"
}

interface StudioShellProps {
  appName: string;
  appSubtitle: string;
  versionLabel: string;
  navItems: NavItem[];
  activeTab: string;
  onTabChange: (id: string) => void;
  statusPillText: string;
  statusPillHealthy?: boolean;
  onOpenSettings?: () => void;
  children: React.ReactNode;
}

export const StudioShell: React.FC<StudioShellProps> = ({
  appName,
  appSubtitle,
  versionLabel,
  navItems,
  activeTab,
  onTabChange,
  statusPillText,
  statusPillHealthy = true,
  onOpenSettings,
  children,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const currentItem = navItems.find((n) => n.id === activeTab);

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[#F4F6FB] text-slate-900">
      {/* Left Midnight Navy Sidebar */}
      <aside
        className={`flex flex-col bg-[#131B2E] text-white transition-all duration-200 border-r border-white/10 shrink-0 ${
          collapsed ? "w-20" : "w-64"
        }`}
      >
        {/* Brand Header */}
        <div className="flex items-center justify-between px-4 h-16 border-b border-white/10">
          <div className="flex items-center gap-3 overflow-hidden">
            <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-indigo-500 to-blue-600 flex items-center justify-center shadow-lg shadow-indigo-500/25 shrink-0">
              <ShieldCheck className="h-5 w-5 text-white" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="font-bold text-sm tracking-tight truncate">{appName}</div>
                <div className="text-[11px] text-slate-400 truncate">{appSubtitle}</div>
              </div>
            )}
          </div>
          <button
            onClick={() => setCollapsed((c) => !c)}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition"
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        {/* Navigation Links */}
        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1.5">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = item.id === activeTab;
            return (
              <button
                key={item.id}
                onClick={() => onTabChange(item.id)}
                className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-all ${
                  active
                    ? "bg-white text-slate-900 shadow-md"
                    : "text-slate-300 hover:bg-white/10 hover:text-white"
                }`}
              >
                <span
                  className={`h-8 w-8 rounded-lg flex items-center justify-center shrink-0 transition ${
                    active ? item.activeBadgeColor : item.badgeColor
                  }`}
                >
                  <Icon className="h-4 w-4" />
                </span>
                {!collapsed && <span className="truncate">{item.label}</span>}
              </button>
            );
          })}
        </nav>

        {/* Footer Version Pill */}
        <div className="p-3 border-t border-white/10">
          <div className="flex items-center justify-between px-3 py-2 rounded-xl bg-white/5 text-xs text-slate-300">
            {!collapsed && <span className="font-medium truncate">ExamNet Studio</span>}
            <span className="px-2 py-0.5 rounded-md bg-indigo-500/20 text-indigo-300 font-semibold">
              {versionLabel}
            </span>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {/* Top Navy Header Bar */}
        <header className="h-14 bg-[#182238] text-white px-6 flex items-center justify-between border-b border-white/10 shrink-0">
          <div className="flex items-center gap-2 text-sm">
            <span className="font-semibold text-base">{currentItem?.label ?? appName}</span>
            <span className="text-slate-400">•</span>
            <span className="text-slate-300 text-xs">{appSubtitle}</span>
          </div>

          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2 px-3 py-1 rounded-full bg-white/10 border border-white/10 text-xs font-medium">
              <span
                className={`h-2 w-2 rounded-full ${
                  statusPillHealthy ? "bg-emerald-400 animate-pulse" : "bg-amber-400"
                }`}
              />
              <span>{statusPillText}</span>
            </div>
            <button
              onClick={() => onTabChange("monitor")}
              className="p-2 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 transition"
              title="Live Monitor"
            >
              <Bell className="h-4 w-4" />
            </button>
            {onOpenSettings && (
              <button
                onClick={onOpenSettings}
                className="p-2 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 transition"
                title="Settings & Logs"
              >
                <Settings className="h-4 w-4" />
              </button>
            )}
          </div>
        </header>

        {/* Scrollable Content Canvas */}
        <main className="flex-1 overflow-y-auto p-6 space-y-6">{children}</main>
      </div>
    </div>
  );
};
