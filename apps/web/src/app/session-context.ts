import { createContext, useContext } from 'react';
import type { MeOut } from '@/api/types';

export interface SessionValue {
  me: MeOut;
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
