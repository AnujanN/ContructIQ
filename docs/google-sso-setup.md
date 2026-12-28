# Google sign-in setup status

For the standard local project services, follow [Optional Google sign-in](../README.md#optional-google-sign-in).
This keeps the current projects, Auth and Storage together. The local provider
callback is `http://127.0.0.1:54321/callback`. Live Google consent and sign-in still
require credentials and verification.

## Alternative Supabase CLI stack

Only follow these steps for a separate CLI instance. Its database and callback
path differ from those of the default project stack.

1. Stop the isolated services with `npm run projects:stop`. Start Supabase locally using the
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
6. Enable asymmetric ES256 or RS256 signing and confirm the issuer publishes its
   public keys under `/.well-known/jwks.json`. Configure `AUTH_ISSUER` in `backend/.env`
   to match the exact Supabase Auth issuer including `/auth/v1`. Apply the migrations,
   set a private password on the CLI database's `constructiq_api` role and configure
   `PROJECT_DATABASE_URL` for that login. Keep each issuer paired with its own database.
7. Restart the API and Vite. Use Workspace setup > Continue with Google. Check successful login,
   cancellation, session refresh, logout and callback handling. Do not claim successful
   authentication from component mocks.
8. Verify that the protected API accepts the session and that projects reopen after refresh.

Official references consulted during setup:
- https://supabase.com/docs/guides/local-development/cli/getting-started
- https://supabase.com/docs/guides/auth/social-sign-in/auth-google
- https://supabase.com/docs/guides/auth/jwts

Google sign-in involves Google's external identity service even while the application runs
locally. It does not require deploying the application to cloud hosting.
