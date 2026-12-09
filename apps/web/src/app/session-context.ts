import { createContext, useContext } from 'react';
import type { MeOut } from '@/api/types';
import type { ActiveCompanyOut } from '@/api/generated/model';

/** Sesión con empresa activa garantizada (el guard impide entrar sin ella). */
export type SessionMe = Omit<MeOut, 'active_company'> & { active_company: ActiveCompanyOut };

export interface SessionValue {
  me: SessionMe;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
  switchCompany: (companyId: string) => Promise<void>;
}

export const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const v = useContext(SessionContext);
  if (!v) throw new Error('useSession fuera de SessionProvider');
  return v;
}
