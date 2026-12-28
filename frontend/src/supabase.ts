import { createClient } from '@supabase/supabase-js';
import { AuthClient } from '@supabase/auth-js';

const url = import.meta.env.VITE_SUPABASE_URL;
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;

const supabase =
  url && key
    ? createClient(url, key, {
        auth: {
          flowType: 'pkce',
          detectSessionInUrl: false,
          persistSession: true,
          autoRefreshToken: true,
        },
      })
    : null;

const localUrl = import.meta.env.VITE_LOCAL_AUTH_URL;
export const localEmail =
  !supabase &&
  import.meta.env.MODE === 'development' &&
  localUrl === 'http://127.0.0.1:54321' &&
  ['127.0.0.1', 'localhost'].includes(window.location.hostname);
export const auth =
  supabase?.auth ??
  (localEmail
    ? new AuthClient({
        url: localUrl,
        storageKey: 'constructiq-local-auth',
        flowType: 'pkce',
        detectSessionInUrl: false,
      })
    : null);

export async function googleAvailable() {
  if (!localEmail) return Boolean(supabase);
  const response = await fetch(localUrl + '/settings', {
    cache: 'no-store',
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) throw new Error('Cannot check local sign-in methods.');
  return (await response.json()).external?.google === true;
}
