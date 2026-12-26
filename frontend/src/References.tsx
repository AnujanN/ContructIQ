import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Layers3 } from 'lucide-react';
import { request } from './api';
import MatchPanel from './MatchPanel';
import type { BoqLine } from './types';

type Summary = {
  accepted: number;
  rejected?: number;
  duplicate_candidates?: number;
  error?: string;
  reason?: string;
};
type Source = {
  id: string;
  version_rank: number;
  filename: string;
  sha256: string;
  finished_at: string;
  parser_version: string;
  summary: Summary;
  metadata: {
    title: string;
    publisher: string;
    edition: string;
    region: string;
    rate_type: string;
    effective_from: string | null;
    effective_to: string | null;
    synthetic: boolean;
    source_url: string | null;
    usage_notes: string;
    retrieved_at: string | null;
  };
};
type Library = {
  sources: Source[];
  runs: { id: string; status: string; summary: Summary; title: string; started_at: string }[];
};
type Rate = {
  code: string;
  description: string;
  unit: string;
  original_unit: string;
  amount: string;
  page: number;
};
const base = '/api/v1/local/references';

export default function References({ lines }: { lines: BoqLine[] }) {
  const [id, setId] = useState('');
  const library = useQuery({
    queryKey: ['references'],
    queryFn: () => request<Library>(base),
    staleTime: 0,
  });
  const sources = library.data?.sources ?? [];
  const current = sources.find((item) => item.id === id) ?? sources[0];
  return (
    <div className="references">
      <section className="page-heading">
        <div>
          <p className="eyebrow">REFERENCE LIBRARY</p>
          <h1>Reference rates</h1>
          <p>Check the source, units and edition before comparing costs.</p>
        </div>
        <button
          className="button secondary"
          disabled={library.isFetching}
          onClick={() => library.refetch()}
        >
          Refresh
        </button>
      </section>
      {library.error ? (
        <p role="alert">{library.error.message}</p>
      ) : library.isPending ? (
        <p role="status">Loading sources…</p>
      ) : current ? (
        <>
          <label className="organization-picker">
            Source and revision
            <select value={current.id} onChange={(event) => setId(event.target.value)}>
              {sources.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.metadata.synthetic ? 'Sample · ' : ''}
                  {item.metadata.title} · {item.metadata.edition} ·{' '}
                  {item.version_rank === 1 ? 'Latest import' : 'Previous import'} ·{' '}
                  {new Date(item.finished_at).toLocaleString()}
                </option>
              ))}
            </select>
          </label>
          <RateTable key={current.id} source={current} lines={lines} />
        </>
      ) : (
        <section className="card source-card">
          <Layers3 size={35} />
          <h2>No verified reference records yet</h2>
          <p>Use the local reference import command to add a schedule or the synthetic sample.</p>
        </section>
      )}
      {!!library.data?.runs?.length && (
        <section className="card setup-card">
          <h2>Recent imports</h2>
          {library.data.runs.map((run) => (
            <div className="import-row" key={run.id}>
              <strong>{run.title}</strong>
              <span>
                {run.status} ·{' '}
                {run.summary.error ||
                  run.summary.reason ||
                  (run.status === 'running'
                    ? 'In progress'
                    : run.summary.accepted +
                      ' accepted · ' +
                      run.summary.rejected +
                      ' rejected · ' +
                      run.summary.duplicate_candidates +
                      ' duplicate candidates')}
              </span>
              <time>{new Date(run.started_at).toLocaleString()}</time>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}

function RateTable({ source, lines }: { source: Source; lines: BoqLine[] }) {
  const [query, setQuery] = useState('');
  const rates = useQuery({
    queryKey: ['rates', source.id],
    queryFn: () => request<Rate[]>(base + '/' + source.id),
  });
  const meta = source.metadata;
  const matches = (rates.data ?? []).filter((row) =>
    [row.code, row.description, row.unit]
      .join(' ')
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );
  return (
    <section className="card setup-card">
      <div className="notice">
        {meta.synthetic
          ? 'Synthetic sample · Invented prices for testing only.'
          : 'Imported schedule · Verify values against the publication before use.'}
      </div>
      <h2>
        {meta.rate_type === 'schedule_work_item_rate'
          ? 'Composite work items'
          : 'Material references'}{' '}
        · {meta.region}
      </h2>
      <p>
        {meta.publisher} · {meta.edition} ·{' '}
        {meta.effective_from ? 'Effective from ' + meta.effective_from : 'Effective date unknown'}
        {meta.effective_to && ' to ' + meta.effective_to}
      </p>
      <details>
        <summary>Source details</summary>
        <p>{meta.usage_notes}</p>
        {meta.source_url && (
          <a className="text-button" href={meta.source_url} rel="noreferrer" target="_blank">
            View publication
          </a>
        )}
        {meta.retrieved_at && <p>Retrieved {new Date(meta.retrieved_at).toLocaleString()}</p>}
        <p>
          {source.filename} · {source.parser_version}
        </p>
        <code>SHA-256 {source.sha256}</code>
      </details>
      <MatchPanel
        runId={source.id}
        lines={lines}
        example={meta.synthetic && meta.rate_type === 'material_reference_rate'}
      />
      <div className="rate-search">
        <input
          type="search"
          aria-label="Search reference rates"
          placeholder="Search code, description or unit"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <span>
          {matches.length} of {source.summary.accepted} rates · {source.summary.rejected} rejected
        </span>
      </div>
      {rates.error ? (
        <p role="alert">{rates.error.message}</p>
      ) : rates.isPending ? (
        <p role="status">Loading rates…</p>
      ) : !matches.length ? (
        <p>No rates match this search.</p>
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Code</th>
                <th>Description</th>
                <th>Unit</th>
                <th>LKR per unit</th>
                <th>Page</th>
              </tr>
            </thead>
            <tbody>
              {matches.map((row) => (
                <tr key={row.code}>
                  <td>{row.code}</td>
                  <td>{row.description}</td>
                  <td title={row.original_unit}>{row.unit}</td>
                  <td>{row.amount.replace(/(\.\d{2}\d*?)0+$/, '$1')}</td>
                  <td>{row.page}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
