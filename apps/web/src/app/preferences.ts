import { useEffect } from 'react';
import { useLocalStorage } from '@mantine/hooks';

export type Density = 'normal' | 'compact';

export function useDensity() {
  const [density, setDensity] = useLocalStorage<Density>({ key: 'erp-density', defaultValue: 'normal' });
  return { density, setDensity, toggle: () => setDensity(density === 'normal' ? 'compact' : 'normal') };
}

/** Refleja la densidad elegida en `<html data-erp-density>` (tokens.css). */
export function useApplyDensity() {
  const { density } = useDensity();
  useEffect(() => {
    document.documentElement.dataset.erpDensity = density;
  }, [density]);
}
