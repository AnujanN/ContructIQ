import type { AuthClient } from '@supabase/auth-js';

export const callbackPath = '/auth/callback';

export async function finishGoogleSignIn(
  client: Pick<InstanceType<typeof AuthClient>, 'exchangeCodeForSession'> | null,
) {
  const { searchParams, hash } = new URL(window.location.href);
  // Remove provider codes and error details before starting any async work.
  window.history.replaceState({}, '', '/');
  const fragment = new URLSearchParams(hash.slice(1));
  for (const params of [searchParams, fragment]) {
    if (params.get('error') === 'access_denied' || params.get('error_code') === 'access_denied') {
      return 'Google sign-in was cancelled. You can try again.';
    }
    if (params.has('error') || params.has('error_code')) {
      return 'Google sign-in failed. Start again from Workspace setup.';
    }
  }
  const code = searchParams.get('code');
  if (!client || !code || searchParams.getAll('code').length !== 1) {
    return 'Sign-in link incomplete. Start again from Workspace setup.';
  }
  try {
    const { data, error } = await client.exchangeCodeForSession(code);
    if (!error && data.session) return null;
  } catch {
    return 'Cannot reach the sign-in service. Check your connection and try again.';
  }
  return 'The sign-in link is invalid or expired. Start again in the same browser.';
}
