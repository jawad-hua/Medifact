"use client";

import { useCallback, useEffect, useState } from "react";
import { apiGet } from "@/lib/api";
import type { FamilyMember } from "@/lib/types";

export function useFamily() {
  const [members, setMembers] = useState<FamilyMember[]>([]);
  const [loaded, setLoaded] = useState(false);
  const load = useCallback(async () => {
    try {
      const data = await apiGet<{ items: FamilyMember[] }>("/api/patient/family");
      setMembers(data.items);
    } catch {
      setMembers([]);
    } finally {
      setLoaded(true);
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);
  return { members, reload: load, loaded };
}
