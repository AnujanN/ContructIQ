import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronRight, Save } from 'lucide-react';
import { money, request } from './api';
import type { Draft, SavedPreview } from './types';

interface Revision {
  id: string;
  revision: number;
  filename: string;
  sheet: string;
  data_kind: SavedPreview['data_kind'];
  total_rows: number;
  review_rows: number;
  calculated_subtotal: string;
  complete_pricing: boolean;
  created_at: string;
}

export interface Workbench {
  draft: Draft | null;
  open: (preview: SavedPreview, projectName: string) => void;
  goToWorkbench: () => void;
}

type Props = {
  project: { id: string; name: string };
  userId: string;
  token: string;
  canSave: boolean;
  workbench: Workbench;
};

export default function Revisions({ project, userId, token, canSave, workbench }: Props) {
  const { draft } = workbench;
  const client = useQueryClient();
  const queryKey = ['boq-uploads', userId, project.id];
  const url = '/api/v1/projects/' + project.id + '/boq-uploads';
  const headers = { Authorization: 'Bearer ' + token };
  const history = useQuery({
    queryKey,
    queryFn: () => request<Revision[]>(url, { headers }),
    staleTime: 0,
    gcTime: 0,
  });
  const save = useMutation({
    mutationFn: (source: Draft) => {
      const body = new FormData();
      body.append('file', source.file);
      body.append('mapping', JSON.stringify(source.preview.mapping));
      body.append('sheet', source.preview.sheet);
      body.append('header_row', String(source.headerRow));
      body.append('data_kind', source.synthetic ? 'synthetic_demo' : 'user_supplied_unverified');
      return request<Revision>(url, { method: 'POST', headers, body });
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey });
    },
    gcTime: 0,
  });
  const open = useMutation({
    mutationFn: (id: string) =>
      request<SavedPreview>('/api/v1/boq-uploads/' + id + '/preview', { headers }),
    gcTime: 0,
  });
  const pending = save.isPending || open.isPending;
  return (
    <section className="revisions" aria-label="BOQ revisions">
      {canSave &&
        (draft ? (
          <div className="revision-draft">
            <strong>
              {draft.preview.filename} · {draft.preview.sheet}
            </strong>
            <p>
              {draft.synthetic ? 'Synthetic sample · ' : ''}
              {draft.preview.total_rows} lines · {draft.preview.review_rows} to review
            </p>
            {draft.preview.error_rows ? (
              <p role="alert">Fix the errors in the workbench before saving.</p>
            ) : (
              <button
                className="button primary"
                disabled={pending || save.isSuccess}
                onClick={() => save.mutate(draft)}
              >
                <Save size={16} />
                {save.isPending ? 'Saving…' : 'Save BOQ to this project'}
              </button>
            )}
            {save.data && (
              <p role="status">
                Saved as revision {save.data.revision}. Identical imports reuse the same revision.
              </p>
            )}
            {save.error && <p role="alert">{save.error.message}</p>}
          </div>
        ) : (
          <button className="button primary" onClick={workbench.goToWorkbench}>
            Prepare a BOQ
          </button>
        ))}
      <h3>BOQ history</h3>
      {history.error ? (
        <p role="alert">{history.error.message}</p>
      ) : history.isPending ? (
        <p role="status">Loading revisions…</p>
      ) : history.data.length === 0 ? (
        <p>No saved revisions yet.</p>
      ) : (
        history.data.map((revision) => (
          <button
            key={revision.id}
            disabled={pending}
            className="project-row"
            onClick={() =>
              open.mutate(revision.id, {
                onSuccess: (preview) => workbench.open(preview, project.name),
              })
            }
          >
            <span>
              Revision {revision.revision} · {revision.filename}
              <small>
                {revision.sheet} · {revision.total_rows} lines · {revision.review_rows} to review
              </small>
              <small>
                {revision.data_kind === 'synthetic_demo' ? 'Sample · ' : ''}
                {revision.complete_pricing ? 'Subtotal' : 'Partial subtotal'} LKR{' '}
                {money(revision.calculated_subtotal)}
              </small>
              <small>{new Date(revision.created_at).toLocaleString()}</small>
            </span>
            <ChevronRight size={18} />
          </button>
        ))
      )}
      {open.isPending && <p role="status">Opening revision…</p>}
      {open.error && <p role="alert">{open.error.message}</p>}
    </section>
  );
}
