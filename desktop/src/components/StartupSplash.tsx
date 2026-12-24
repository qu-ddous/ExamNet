import React from "react";
import { Loader2 } from "lucide-react";

interface StartupSplashProps {
  stage: string;
  detail: string;
}

export const StartupSplash: React.FC<StartupSplashProps> = ({ stage, detail }) => {
  return (
    <div className="min-h-screen w-screen bg-gradient-to-br from-[#F4F6FB] via-[#EEF2FA] to-[#E6ECF8] flex flex-col items-center justify-center p-6 select-none">
      <div className="max-w-md w-full text-center space-y-6">
        {/* Supplied ExamNet Logo */}
        <div className="flex justify-center">
          <img
            src="./ExamNet_Desktop_Icon.png"
            alt="ExamNet Logo"
            className="h-28 w-28 rounded-3xl shadow-2xl shadow-indigo-900/20 object-contain"
          />
        </div>

        {/* Brand Title */}
        <div className="space-y-1.5">
          <h1 className="text-4xl font-extrabold tracking-tight">
            <span className="text-[#131B2E]">Exam</span>
            <span className="text-amber-500">Net</span>
          </h1>
          <div className="flex items-center justify-center gap-3 text-xs font-medium text-slate-500">
            <span className="h-px w-8 bg-slate-300" />
            <span>Offline Multi-Client Secure Quiz System</span>
            <span className="h-px w-8 bg-slate-300" />
          </div>
        </div>

        {/* Real Startup Stage Indicator (No Fake Progress) */}
        <div className="bg-white/90 backdrop-blur rounded-2xl border border-slate-200/80 shadow-card p-5 space-y-2.5">
          <div className="flex items-center justify-center gap-2.5 text-sm font-bold text-slate-800">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
            <span>{stage}</span>
          </div>
          <p className="text-xs text-slate-500">{detail}</p>
        </div>

        <div className="text-[11px] text-slate-400">ExamNet Studio v1.0.0 • 100% Offline LAN</div>
      </div>
    </div>
  );
};
