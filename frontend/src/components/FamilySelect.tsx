"use client";

import { Users } from "lucide-react";
import type { FamilyMember } from "@/lib/types";

export default function FamilySelect({
  members,
  value,
  onChange,
  className = "",
}: {
  members: FamilyMember[];
  value: string;
  onChange: (value: string) => void;
  className?: string;
}) {
  if (members.length === 0) return null;
  return (
    <label className={`inline-flex items-center gap-2 text-xs text-slate-600 ${className}`}>
      <Users className="h-3.5 w-3.5 text-teal-600" />
      <span className="font-medium">Viewing</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="min-h-[44px] rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-navy-900 outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/20 sm:min-h-0"
      >
        <option value="">My own records</option>
        {members.map((m) => (
          <option key={m.id} value={m.id}>
            {m.full_name} ({m.relation})
          </option>
        ))}
      </select>
    </label>
  );
}
