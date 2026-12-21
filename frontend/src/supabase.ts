import { createClient } from '@supabase/supabase-js';
import { AuthClient } from '@supabase/auth-js';

const url = import.meta.env.VITE_SUPABASE_URL;
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;

const supabase =
  url && key
    ? createClient(url, key, {
        auth: {
          flowType: 'pkce',
          detectSessionInUrl: true,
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
