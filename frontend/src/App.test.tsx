import { render, screen, waitFor, cleanup } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import App from './App';
import { money } from './api';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function mount() {
  return render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
        })
      }
    >
      <App />
    </QueryClientProvider>,
  );
}

test('empty workbench does not invent totals or reference records', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue({ ok: true, json: async () => ({ mode: 'local' }) }),
  );
  mount();
  expect(screen.getByRole('heading', { name: /Your quantities/ })).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /Export review/ })).toBeDisabled();
  await userEvent.click(screen.getByRole('button', { name: 'Reference sources' }));
  expect(await screen.findByText('No verified reference records yet')).toBeInTheDocument();
});

test('upload requires mapping confirmation and renders server validation', async () => {
  const fetchMock = vi.fn().mockImplementation(async (url: string) => {
    const payload = url.endsWith('/inspect')
      ? {
          filename: 'test.csv',
          sha256: 'hash',
          sheet: 'CSV',
          sheets: ['CSV'],
          header_row: 1,
          headers: ['Description', 'Quantity', 'Unit', 'Unit Rate'],
          row_count: 1,
          sample: [{ Description: 'Concrete', Quantity: '2', Unit: 'm3', 'Unit Rate': '' }],
        }
      : url.endsWith('/preview')
        ? {
            filename: 'test.csv',
            sheet: 'CSV',
            sha256: 'hash',
            total_rows: 1,
            priced_rows: 0,
            review_rows: 1,
            error_rows: 0,
            calculated_subtotal: '0.00',
            complete_pricing: false,
            lines: [
              {
                row_number: 2,
                description: 'Concrete',
                original: { Description: 'Concrete' },
                quantity: '2',
                original_unit: 'm3',
                normalized_unit: 'm³',
                unit_rate: null,
                original_amount: null,
                calculated_amount: null,
                issues: [
                  {
                    field: 'rate',
                    severity: 'warning',
                    message: 'No usable unit rate; excluded from calculated subtotal.',
                  },
                ],
              },
            ],
          }
        : { mode: 'local' };
    return { ok: true, json: async () => payload };
  });
  vi.stubGlobal('fetch', fetchMock);
  const { container } = mount();
  const upload = container.querySelector('input[type="file"]') as HTMLInputElement;
  await userEvent.upload(
    upload,
    new File(['Description,Quantity,Unit\nConcrete,2,m3'], 'test.csv', { type: 'text/csv' }),
  );
  const confirm = await screen.findByRole('button', { name: /Confirm columns/ });
  expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('/preview'))).toBe(false);
  await userEvent.click(confirm);
  await screen.findByText('1 to review');
  expect(screen.getByText(/1 line\(s\) excluded/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Concrete' }));
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  expect(screen.getByText(/No usable unit rate/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'Close line details' }));
  const makeUrl = vi.fn().mockReturnValue('blob:test-review');
  vi.stubGlobal('URL', { createObjectURL: makeUrl, revokeObjectURL: vi.fn() });
  const clickDownload = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  await userEvent.click(screen.getByRole('button', { name: /Export review/ }));
  expect(clickDownload).toHaveBeenCalledOnce();
  const exportedBlob = makeUrl.mock.calls[0][0] as Blob;
  const exportedText = await new Promise<string>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.readAsText(exportedBlob);
  });
  const exported = JSON.parse(exportedText);
  expect(exported.data_kind).toBe('user_supplied_unverified');
  expect(exported.calculated_subtotal).toBe('0.00');
  expect(exported.sha256).toBe('hash');
  expect(exported.limitations).toContain('No official-rate matching or AI analysis performed.');
  await userEvent.clear(screen.getByRole('spinbutton', { name: 'Header row' }));
  await userEvent.type(screen.getByRole('spinbutton', { name: 'Header row' }), '2');
  expect(screen.getByRole('button', { name: /Export review/ })).toBeDisabled();
  expect(screen.getByRole('button', { name: /Confirm columns/ })).toBeDisabled();
  await userEvent.click(screen.getByRole('button', { name: 'Clear' }));
  await waitFor(() => expect(screen.getByRole('button', { name: /Export review/ })).toBeDisabled());
});

test('large decimal strings retain exact digits for display', () => {
  expect(money('999999999999999999.99')).toBe('999,999,999,999,999,999.99');
  expect(money('0')).toBe('0.00');
  expect(money(null)).toBe('—');
});

test('reference search preserves sample labels, exact rates and import status', async () => {
  const source = {
    id: 'run',
    version_rank: 1,
    summary: { accepted: 2, rejected: 0 },
    metadata: {
      title: 'Samples',
      region: 'Colombo',
      synthetic: true,
      rate_type: 'material_reference_rate',
    },
  };
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => ({
      ok: true,
      json: async () =>
        url.endsWith('/run')
          ? [
              { code: 'A1', description: 'Steel', amount: '123.450000', unit: 'kg', page: 1 },
              { code: 'A2', description: 'Sand', amount: '91.123456', unit: 'm³', page: 2 },
            ]
          : {
              sources: [source],
              runs: [
                {
                  id: 'retry',
                  title: 'Samples',
                  status: 'duplicate',
                  summary: { reason: 'Same file' },
                },
              ],
            },
    })),
  );
  mount();
  await userEvent.click(screen.getByRole('button', { name: 'Reference sources' }));
  expect(await screen.findByText('123.45')).toBeInTheDocument();
  expect(screen.getByText(/Synthetic sample/)).toBeInTheDocument();
  expect(screen.getByText(/duplicate · Same file/)).toBeInTheDocument();
  await userEvent.type(screen.getByRole('searchbox'), 'sand');
  expect(screen.getByText('91.123456')).toBeInTheDocument();
  expect(screen.queryByText('Steel')).toBeNull();
});
