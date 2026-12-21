import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Building2, FolderOpen, ChevronRight } from 'lucide-react';
import { request } from './api';
import Revisions, { type Workbench } from './Revisions';

type Organization = { id: string; name: string; role: 'owner' | 'admin' | 'qs_editor' | 'viewer' };
type Project = { id: string; name: string; organization_id: string; created_at: string };
type Account = { userId: string; token: string; workbench: Workbench };

function projectRequest<T>(token: string, path: string, name?: string) {
  return request<T>('/api/v1/' + path, {
    method: name ? 'POST' : 'GET',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: name ? JSON.stringify({ name }) : undefined,
  });
}

function CreateForm({
  kind,
  save,
}: {
  kind: 'organization' | 'project';
  save: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState('');
  const create = useMutation({ mutationFn: save, onSuccess: () => setName('') });
  return (
    <form
      className="project-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (name.trim() && !create.isPending) create.mutate(name.trim());
      }}
    >
      <label>
        New {kind} name
        <input
          required
          maxLength={120}
          value={name}
          disabled={create.isPending}
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <button className="button primary" disabled={!name.trim() || create.isPending}>
        {create.isPending ? 'Saving…' : 'Create ' + kind}
      </button>
      {create.error && <p role="alert">{create.error.message}</p>}
    </form>
  );
}

export default function Projects({ userId, token, workbench }: Account) {
  const client = useQueryClient();
  const [selection, setSelection] = useState('');
  const queryKey = ['organizations', userId];
  const organizations = useQuery({
    queryKey,
    queryFn: () => projectRequest<Organization[]>(token, 'organizations'),
    gcTime: 0,
    staleTime: 0,
  });
  const current =
    organizations.data?.find((org) => org.id === selection) ?? organizations.data?.[0];

  return (
    <>
      <section className="page-heading">
        <div>
          <p className="eyebrow">WORKSPACE</p>
          <h1>Projects</h1>
          <p>Choose an organization to see its saved projects.</p>
        </div>
      </section>
      {organizations.isPending ? (
        <p role="status">Loading organizations…</p>
      ) : organizations.error ? (
        <p role="alert">{organizations.error.message}</p>
      ) : (
        <div className="setup-grid project-grid">
          <section className="card setup-card">
            <Building2 size={26} />
            <h2>Organization</h2>
            {current ? (
              <label className="organization-picker">
                Current organization
                <select value={current.id} onChange={(event) => setSelection(event.target.value)}>
                  {organizations.data.map((org) => (
                    <option key={org.id} value={org.id}>
                      {org.name} · {org.role}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <p>Create your first organization. Your account will be its owner.</p>
            )}
            <CreateForm
              kind="organization"
              save={async (name) => {
                const created = await projectRequest<Organization>(token, 'organizations', name);
                setSelection(created.id);
                await client.invalidateQueries({ queryKey });
              }}
            />
          </section>
          {current ? (
            <ProjectList
              key={current.id}
              org={current}
              userId={userId}
              token={token}
              workbench={workbench}
            />
          ) : (
            <section className="card setup-card">
              <FolderOpen size={26} />
              <h2>Saved projects</h2>
              <p>Your projects will appear here once you create an organization.</p>
            </section>
          )}
        </div>
      )}
    </>
  );
}

function ProjectList({ org, userId, token, workbench }: Account & { org: Organization }) {
  const client = useQueryClient();
  const [id, setId] = useState('');
  const queryKey = ['projects', userId, org.id];
  const path = 'organizations/' + org.id + '/projects';
  const projects = useQuery({
    queryKey,
    queryFn: () => projectRequest<Project[]>(token, path),
    gcTime: 0,
    staleTime: 0,
  });
  const detail = useQuery({
    queryKey: [...queryKey, id],
    queryFn: () => projectRequest<Project>(token, 'projects/' + id),
    enabled: Boolean(id),
    gcTime: 0,
    staleTime: 0,
  });
  return (
    <section className="card setup-card">
      <FolderOpen size={26} />
      <h2>{org.name}</h2>
      {id ? (
        <>
          {detail.error ? (
            <p role="alert">{detail.error.message}</p>
          ) : detail.data ? (
            <>
              <h3>{detail.data.name}</h3>
              <p>Created {new Date(detail.data.created_at).toLocaleString()}</p>
              <Revisions
                key={detail.data.id}
                project={detail.data}
                userId={userId}
                token={token}
                canSave={org.role !== 'viewer'}
                workbench={workbench}
              />
            </>
          ) : (
            <p role="status">Opening project…</p>
          )}
          <button className="button secondary" onClick={() => setId('')}>
            All projects
          </button>
        </>
      ) : (
        <>
          {projects.error ? (
            <p role="alert">{projects.error.message}</p>
          ) : projects.isPending ? (
            <p role="status">Loading projects…</p>
          ) : !projects.data.length ? (
            <p>No saved projects in this organization.</p>
          ) : (
            projects.data.map((project) => (
              <button key={project.id} className="project-row" onClick={() => setId(project.id)}>
                <span>
                  {project.name}
                  <small>{new Date(project.created_at).toLocaleString()}</small>
                </span>
                <ChevronRight size={18} />
              </button>
            ))
          )}
          {org.role === 'viewer' ? (
            <p>Viewer access · You can open projects.</p>
          ) : (
            <CreateForm
              kind="project"
              save={async (name) => {
                const project = await projectRequest<Project>(token, path, name);
                await client.invalidateQueries({ queryKey });
                setId(project.id);
              }}
            />
          )}
        </>
      )}
    </section>
  );
}
