export interface BatchResult<T> {
  ok: T[];
  failed: { item: T; error: unknown }[];
}

/** Ejecuta una acción por elemento, en secuencia (los endpoints son por documento), con progreso. */
export async function runBatch<T>(
  items: readonly T[],
  action: (item: T) => Promise<unknown>,
  onProgress?: (done: number, total: number) => void,
): Promise<BatchResult<T>> {
  const result: BatchResult<T> = { ok: [], failed: [] };
  let done = 0;
  for (const item of items) {
    try {
      await action(item);
      result.ok.push(item);
    } catch (error) {
      result.failed.push({ item, error });
    }
    done += 1;
    onProgress?.(done, items.length);
  }
  return result;
}
