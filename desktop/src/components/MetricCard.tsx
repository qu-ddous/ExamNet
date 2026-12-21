import React from "react";

interface MetricCardProps {
  label: string;
  value: string | number;
  subtitle: string;
  icon: React.ComponentType<{ className?: string }>;
  iconBg: string; // e.g. "bg-indigo-600 shadow-indigo-500/30"
  accentBarColor?: string;
}

export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  subtitle,
  icon: Icon,
  iconBg,
  accentBarColor = "bg-indigo-500",
}) => {
  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 shadow-card hover:shadow-card-hover transition-shadow p-4 flex flex-col justify-between">
      <div className="flex items-start justify-between mb-3">
        <div className={`h-10 w-10 rounded-xl flex items-center justify-center text-white shadow-md ${iconBg}`}>
          <Icon className="h-5 w-5" />
        </div>
      </div>
      <div>
        <div className="text-xs font-medium text-slate-500">{label}</div>
        <div className="text-2xl font-bold text-slate-900 tracking-tight mt-0.5">{value}</div>
        <div className="text-[11px] text-slate-400 mt-0.5 truncate">{subtitle}</div>
      </div>
      <div className="mt-3 h-1 w-full rounded-full bg-slate-100 overflow-hidden">
        <div className={`h-full w-2/3 rounded-full opacity-75 ${accentBarColor}`} />
      </div>
    </div>
  );
};
