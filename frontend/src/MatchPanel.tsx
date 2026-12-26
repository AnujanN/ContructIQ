import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import type { BoqLine } from './types';
import { request } from './api';

type Results = {
  method: string;
  candidates: {
    code: string;
    description: string;
    page: number;
    unit: string;
    score: number;
    shared_terms: string[];
    warnings: string[];
  }[];
  excluded: Record<string, number>;
};

const reasons: Record<string, string> = {
  rate_type: 'different rate type',
  unit: 'incompatible or unknown unit',
  specification: 'conflicting numeric specifications',
  wording: 'no shared descriptive terms',
};

export default function MatchPanel({
  runId,
  lines,
  example,
}: {
  runId: string;
  lines: BoqLine[];
  example: boolean;
}) {
  const [description, setDescription] = useState('');
  const [unit, setUnit] = useState('');
  const [kind, setKind] = useState('');
  const [row, setRow] = useState('');
  const match = useMutation({
    mutationFn: () =>
      request<Results>('/api/v1/local/references/' + runId + '/matches', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ description, unit, rate_type: kind, k: 3 }),
      }),
    gcTime: 0,
  });
  function fill(next: string, measure: string, number = '') {
    match.reset();
    setDescription(next);
    setUnit(measure);
    setRow(number);
  }
  return (
    <section className="match-panel" aria-label="Description matching">
      <h3>Find similar items</h3>
      <p>Check up to three candidates in this source. Your BOQ prices stay unchanged.</p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          match.mutate();
        }}
      >
        {lines.length > 0 && (
          <label className="match-wide">
            Workbench line
            <select
              value={row}
              disabled={match.isPending}
              onChange={(event) => {
                const line = lines.find((item) => String(item.row_number) === event.target.value);
                setKind('');
                fill(line?.description ?? '', line?.original_unit ?? '', event.target.value);
              }}
            >
              <option value="">Enter a description</option>
              {lines.map((item) => (
                <option key={item.row_number} value={item.row_number}>
                  Row {item.row_number} · {item.description}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="match-wide">
          Item description
          <input
            required
            maxLength={2000}
            disabled={match.isPending}
            value={description}
            placeholder="Reinforcement steel bars 12mm"
            onChange={(event) => fill(event.target.value, unit)}
          />
        </label>
        <label>
          Unit
          <input
            required
            maxLength={50}
            disabled={match.isPending}
            placeholder="kg"
            value={unit}
            onChange={(event) => fill(description, event.target.value)}
          />
        </label>
        <label>
          Item type
          <select
            required
            value={kind}
            disabled={match.isPending}
            onChange={(event) => {
              match.reset();
              setKind(event.target.value);
            }}
          >
            <option value="">Choose type</option>
            <option value="material_reference_rate">Material only</option>
            <option value="schedule_work_item_rate">Composite work item</option>
          </select>
        </label>
        <button
          className="button primary"
          disabled={match.isPending || !description.trim() || !unit.trim() || !kind}
        >
          {match.isPending ? 'Comparing…' : 'Find candidates'}
        </button>
        {example && (
          <button
            type="button"
            className="text-button"
            disabled={match.isPending}
            onClick={() => {
              fill('Reinforcement steel bars 12mm', 'kg');
              setKind('material_reference_rate');
            }}
          >
            Try steel example
          </button>
        )}
      </form>
      {match.error && <p role="alert">{match.error.message}</p>}
      {match.data && (
        <div aria-live="polite">
          <p>
            {match.data.candidates.length
              ? 'Review required · Text similarity uses a 0–1 scale. Check grade, scope and dimensions before use.'
              : 'No compatible candidate found.'}
          </p>
          {match.data.candidates.map((item) => (
            <article key={item.code}>
              <strong>
                {item.code} · {item.description}
              </strong>
              <p>
                Similarity {item.score.toFixed(3)} · {item.unit} · Page {item.page}
              </p>
              <p>Shared terms · {item.shared_terms.join(', ')}</p>
              {item.warnings.map((text) => (
                <p key={text}>{text}</p>
              ))}
            </article>
          ))}
          {Object.entries(match.data.excluded).map(([reason, count]) => (
            <small key={reason}>
              {count} excluded · {reasons[reason]}
            </small>
          ))}
        </div>
      )}
    </section>
  );
}
