import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import App from './App';
import Revisions from './Revisions';

vi.mock('./supabase', () => ({
  localEmail: true,
  auth: {
    onAuthStateChange(callback: (event: string, session: unknown) => void) {
      callback('INITIAL_SESSION', { user: { id: 'user' }, access_token: 'session' });
      return { data: { subscription: { unsubscribe: vi.fn() } } };
    },
  },
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test('a viewer can retry a failed download and save the verified original', async () => {
  const revision = {
    id: 'boq',
    filename: 'bids.xlsx',
    revision: 1,
    original_available: true,
    created_at: '2026-01-01',
    calculated_subtotal: '24',
  };
  let corrupt = true;
  const mock = vi.fn(async (url: string, options: RequestInit) => {
    if (url === '/api/v1/boq-uploads/boq/original') {
      expect(options.headers).toEqual({ Authorization: 'Bearer session' });
      return { ok: !corrupt, blob: async () => new Blob(['workbook']) };
    }
    return {
      ok: true,
      json: async () => [
        revision,
        { ...revision, id: 'old', revision: 2, original_available: false },
      ],
    };
  });
  vi.stubGlobal('fetch', mock);
  vi.stubGlobal(
    'URL',
    class extends URL {
      static createObjectURL = () => 'blob:example';
      static revokeObjectURL = vi.fn();
    },
  );
  const save = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Revisions
        project={{ id: 'job', name: 'Pier' }}
        userId="viewer"
        token="session"
        canSave={false}
        workbench={{ draft: null, open: vi.fn(), goToWorkbench: vi.fn() }}
      />
    </QueryClientProvider>,
  );
  const download = await screen.findByRole('button', { name: /Download original/ });
  expect(screen.getByText(/Original unavailable/)).toBeInTheDocument();
  await userEvent.click(download);
  await screen.findByText(/Could not retrieve and verify/);
  expect(save).not.toHaveBeenCalled();
  corrupt = false;
  await userEvent.click(download);
  await waitFor(() => expect(save).toHaveBeenCalledOnce());
  expect(save.mock.instances[0]).toHaveProperty('download', 'bids.xlsx');
});

function mount() {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <App />
    </QueryClientProvider>,
  );
}

test('save a validated sample, reopen after reload, and inspect a saved line', async () => {
  const project = { id: 'job', name: 'North pier', created_at: '2026-01-01' };
  const mapping = { description: 'Description', quantity: 'Quantity', unit: 'Unit' };
  const preview = {
    filename: 'demo-boq.csv',
    sheet: 'CSV',
    mapping,
    headers: Object.values(mapping),
    sheets: ['CSV'],
    header_row: 1,
    row_count: 1,
    sample: [],
    total_rows: 1,
    error_rows: 0,
    review_rows: 0,
    priced_rows: 1,
    calculated_subtotal: '20.00',
    complete_pricing: true,
    lines: [
      {
        row_number: 2,
        description: 'Footing',
        quantity: '2',
        original_unit: 'm3',
        normalized_unit: 'm³',
        unit_rate: '10',
        original_amount: null,
        calculated_amount: '20.00',
        original: { Description: 'Footing', Quantity: '2', Unit: 'm3' },
        issues: [],
      },
    ],
  };
  const revision = {
    ...preview,
    id: 'boq',
    project_id: 'job',
    revision: 1,
    created_at: '2026-01-01',
    data_kind: 'synthetic_demo',
    persisted: true,
  };
  let stored = false;
  const mock = vi.fn(async (url: string, options: RequestInit) => {
    if (url === '/demo-boq.csv') return { ok: true, blob: async () => new Blob(['csv']) };
    const routes: Record<string, unknown> = {
      '/api/v1/local/status': {},
      '/api/v1/local/boq/inspect': preview,
      '/api/v1/local/boq/preview': preview,
      '/api/v1/organizations': [{ id: 'org', role: 'owner', name: 'Colombo' }],
      '/api/v1/organizations/org/projects': [project],
      '/api/v1/projects/job': project,
      '/api/v1/projects/job/boq-uploads': stored ? [revision] : [],
      '/api/v1/boq-uploads/boq/preview': revision,
    };
    if (url.endsWith('/boq-uploads') && options.method === 'POST') {
      stored = true;
      return { ok: true, json: async () => revision };
    }
    return { ok: true, json: async () => routes[url] };
  });
  vi.stubGlobal('fetch', mock);
  const click = async (name: RegExp) =>
    userEvent.click(await screen.findByRole('button', { name }));
  const view = mount();
  await click(/Try the sample BOQ/);
  await click(/Confirm columns/);
  await click(/Choose project to save/);
  await click(/North pier/);
  await click(/Save BOQ to this project/);
  await screen.findByText(/Saved as revision 1/);
  const sent = mock.mock.calls.find(
    ([path, opts]) => path.endsWith('/boq-uploads') && opts.method === 'POST',
  )![1];
  expect(sent.headers).toEqual({ Authorization: 'Bearer session' });
  const body = sent.body as FormData;
  expect(body.get('file')).toBeInstanceOf(File);
  expect(body.get('data_kind')).toBe('synthetic_demo');
  expect(body.get('mapping')).toBe(JSON.stringify(mapping));
  view.unmount();
  mount();
  await click(/^Projects$/);
  await click(/North pier/);
  await click(/Revision 1/);
  expect(
    await screen.findByRole('heading', { name: /North pier · Revision 1/ }),
  ).toBeInTheDocument();
  await click(/Footing/);
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  await click(/Close line details/);
  await click(/Prepare another BOQ/);
  expect(screen.queryByText('Footing')).toBeNull();
});
