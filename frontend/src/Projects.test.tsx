import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import Projects from './Projects';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function mount() {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <Projects
        userId="first"
        token="session"
        workbench={{ draft: null, open: vi.fn(), goToWorkbench: vi.fn() }}
      />
    </QueryClientProvider>,
  );
}

const org = { id: 'org', name: 'Colombo', role: 'owner' };
const project = {
  id: 'job',
  name: 'West wing',
  organization_id: 'org',
  created_at: '2026-01-02T00:00:00Z',
};

test('create an organization, save a project, and reopen it from a new view', async () => {
  let registered = false;
  let saved = false;
  const fetchMock = vi.fn(async (url: string, options: RequestInit) => {
    const create = options.method === 'POST';
    if (create && url.endsWith('/organizations')) registered = true;
    if (create && url.endsWith('/org/projects')) saved = true;
    const data = url.endsWith('/organizations')
      ? create
        ? org
        : registered
          ? [org]
          : []
      : url.endsWith('/org/projects')
        ? create
          ? project
          : saved
            ? [project]
            : []
        : project;
    return { ok: true, json: async () => (url.endsWith('/boq-uploads') ? [] : data) };
  });
  vi.stubGlobal('fetch', fetchMock);
  const view = mount();
  await userEvent.type(await screen.findByLabelText('New organization name'), 'Colombo');
  await userEvent.click(screen.getByRole('button', { name: 'Create organization' }));
  await userEvent.type(await screen.findByLabelText('New project name'), 'West wing');
  await userEvent.click(screen.getByRole('button', { name: 'Create project' }));
  await screen.findByRole('heading', { name: 'West wing' });
  expect(fetchMock).toHaveBeenCalledWith(
    '/api/v1/organizations/org/projects',
    expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({ name: 'West wing' }),
      headers: expect.objectContaining({ Authorization: 'Bearer session' }),
    }),
  );
  view.unmount();
  mount();
  await userEvent.click(await screen.findByRole('button', { name: /West wing/ }));
  await screen.findByRole('heading', { name: 'West wing' });
  expect(fetchMock.mock.calls.filter(([url]) => url === '/api/v1/projects/job')).toHaveLength(2);
});

test('viewer can open a project but has no project creation form', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => ({
      ok: true,
      json: async () => (url.endsWith('/organizations') ? [{ ...org, role: 'viewer' }] : [project]),
    })),
  );
  mount();
  expect(await screen.findByRole('button', { name: /West wing/ })).toBeInTheDocument();
  expect(screen.queryByLabelText('New project name')).toBeNull();
});
