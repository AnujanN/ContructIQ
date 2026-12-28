import { StrictMode } from 'react';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import App from './App';

const stub = vi.hoisted(() => ({
  enabled: vi.fn(),
  exchange: vi.fn(),
  start: vi.fn(),
  logout: vi.fn(),
  emit: (() => {}) as (event: string, session: unknown) => void,
}));

vi.mock('./supabase', () => ({
  localEmail: true,
  googleAvailable: stub.enabled,
  auth: {
    exchangeCodeForSession: stub.exchange,
    signInWithOAuth: stub.start,
    signOut: stub.logout,
    onAuthStateChange(callback: typeof stub.emit) {
      stub.emit = callback;
      callback('INITIAL_SESSION', null);
      return { data: { subscription: { unsubscribe: vi.fn() } } };
    },
  },
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
  window.history.replaceState({}, '', '/');
});

function mount(path = '/', enabled = true) {
  window.history.replaceState({}, '', path);
  stub.enabled.mockResolvedValue(enabled);
  const fetcher = vi.fn(async (url: string) => ({
    ok: true,
    json: async () => (url.endsWith('/organizations') ? [] : {}),
  }));
  vi.stubGlobal('fetch', fetcher);
  render(
    <StrictMode>
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
  return fetcher;
}

const setup = () => userEvent.click(screen.getByRole('button', { name: 'Workspace setup' }));

test('email remains available when Google is disabled', async () => {
  mount('/', false);
  await setup();
  await screen.findByText(/Google sign-in is not configured/);
  expect(screen.getByLabelText('Email')).toBeInTheDocument();
  expect(screen.queryByText('Continue with Google')).toBeNull();
});

test('Google starts on the current origin and startup failures allow retry', async () => {
  stub.start.mockResolvedValue({ error: new Error('provider detail') });
  mount();
  await setup();
  await userEvent.click(await screen.findByRole('button', { name: 'Continue with Google' }));
  expect(stub.start).toHaveBeenCalledWith({
    provider: 'google',
    options: { redirectTo: window.location.origin + '/auth/callback' },
  });
  await screen.findByText(/Google sign-in could not start/);
  expect(screen.queryByText(/provider detail/)).toBeNull();
});

test.each([
  ['?error=access_denied&error_description=private', /was cancelled/],
  ['#error=access_denied', /was cancelled/],
  ['?code=private#error=server_error', /Google sign-in failed/],
  ['?code=one&code=private', /link incomplete/],
  ['', /link incomplete/],
] as const)('reject incomplete or cancelled callbacks %s', async (suffix, message) => {
  mount('/auth/callback' + suffix);
  await screen.findByText(message);
  expect(window.location.href).toBe(window.location.origin + '/');
  expect(screen.queryByText(/private/)).toBeNull();
  expect(stub.exchange).not.toHaveBeenCalled();
});

test('an invalid code is cleared and exchanged only once', async () => {
  stub.exchange.mockResolvedValue({ error: new Error('expired'), data: { session: null } });
  mount('/auth/callback?code=one-use');
  await screen.findByText(/invalid or expired/);
  expect(stub.exchange).toHaveBeenCalledExactlyOnceWith('one-use');
  expect(window.location.search).toBe('');
});

test('callback opens projects and local sign-out clears access', async () => {
  const session = { user: { id: 'user', email: 'test@example.com' }, access_token: 'access' };
  stub.exchange.mockImplementation(async () => {
    await Promise.resolve();
    stub.emit('SIGNED_IN', session);
    return { data: { session }, error: null };
  });
  stub.logout.mockImplementation(async () => {
    stub.emit('SIGNED_OUT', null);
    return { error: null };
  });
  const fetcher = mount('/auth/callback?code=one-use');
  await waitFor(() =>
    expect(fetcher).toHaveBeenCalledWith(
      '/api/v1/organizations',
      expect.objectContaining({
        headers: expect.objectContaining({ Authorization: 'Bearer access' }),
      }),
    ),
  );
  expect(stub.exchange).toHaveBeenCalledExactlyOnceWith('one-use');
  expect(window.location.pathname).toBe('/');
  await setup();
  await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }));
  expect(stub.logout).toHaveBeenCalledWith({ scope: 'local' });
  await screen.findByLabelText('Email');
  expect(screen.queryByText(/test@example.com/)).toBeNull();
});
