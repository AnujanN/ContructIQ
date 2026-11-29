export async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 30000);
  try {
    const response = await fetch(url, { ...options, signal: controller.signal });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(body?.error?.message || `Request failed (${response.status}).`);
    }
    return (await response.json()) as T;
  } catch (error) {
    if (
      error instanceof TypeError ||
      (error instanceof DOMException && error.name === 'AbortError')
    ) {
      throw new Error(
        'The local API is unavailable or timed out. Start it with npm run dev and retry.',
      );
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

// Keep Decimal strings exact. Floating-point conversion is not needed for display.
export function money(value: string | null): string {
  if (value === null) return '—';
  const [integer, fraction = ''] = value.split('.');
  return `${integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${fraction.padEnd(2, '0')}`;
}
