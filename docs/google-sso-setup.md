# Google sign-in setup status

Status: frontend integration prepared; no Supabase instance or Google OAuth provider has
been connected or verified. No backend JWT-protected business API exists in this slice.

1. Start Docker Desktop's Linux engine and initialize/start Supabase locally using the
   pinned project CLI. Follow its generated configuration and current local-development docs.
2. Create a Google Cloud OAuth application and web client. Use the exact callback URL for
   that local Supabase Auth instance as Google's authorized redirect URI. Do not confuse
   the Supabase provider callback with the frontend `/auth/callback` route.
3. Configure Google's provider ID/secret in local Supabase using environment references
   supported by the installed CLI. Keep secret values in ignored environment files.
4. Allow `http://127.0.0.1:5173/auth/callback` as the frontend redirect and configure the
   site URL consistently. If using `localhost`, configure that origin explicitly too.
5. Copy `frontend/.env.example` to `frontend/.env.local`. Set the real local Supabase URL
   and its publishable/anon browser key. Never use a secret/service-role key in `VITE_*`.
6. Restart Vite. Use Workspace setup > Continue with Google. Check successful login,
   cancellation, session refresh, logout and callback handling. Do not claim successful
   authentication from component mocks.
7. Implement backend verification against the configured signing-key scheme, including
   issuer, audience, signature, expiration, required subject and key rotation. Test before
   enabling project persistence. Local CLI signing configuration must be inspected first.

Official references consulted during setup:
- https://supabase.com/docs/guides/local-development/cli/getting-started
- https://supabase.com/docs/guides/auth/social-sign-in/auth-google
- https://supabase.com/docs/guides/auth/jwts

Google sign-in involves Google's external identity service even while the application runs
locally. It does not require deploying the application to cloud hosting.
