import { render, screen, cleanup } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import MatchPanel from './MatchPanel';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test('a search explains the suggestion and clears stale scores after editing', async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({
      candidates: [
        {
          code: 'M03',
          description: 'Demo steel 12 mm',
          page: 1,
          unit: 'kg',
          score: 0.7,
          shared_terms: ['12mm', 'steel'],
          warnings: ['Some description terms differ.'],
        },
      ],
      excluded: { unit: 3 },
    }),
  });
  vi.stubGlobal('fetch', fetchMock);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MatchPanel lines={[]} runId="run" example />
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getByRole('button', { name: 'Try steel example' }));
  await userEvent.click(screen.getByRole('button', { name: 'Find candidates' }));
  expect(await screen.findByText(/M03 · Demo steel/)).toBeInTheDocument();
  expect(screen.getByText(/3 excluded/)).toBeInTheDocument();
  expect(screen.getByText(/Review required/)).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith(
    '/api/v1/local/references/run/matches',
    expect.objectContaining({
      body: JSON.stringify({
        description: 'Reinforcement steel bars 12mm',
        unit: 'kg',
        rate_type: 'material_reference_rate',
        k: 3,
      }),
    }),
  );
  await userEvent.clear(screen.getByLabelText('Unit'));
  expect(screen.queryByText(/M03 · Demo steel/)).toBeNull();
});
