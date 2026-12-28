import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  ArrowDownToLine,
  Building2,
  Check,
  CheckCheck,
  ChevronDown,
  CircleHelp,
  FileSpreadsheet,
  FolderOpen,
  Layers3,
  LayoutDashboard,
  ListChecks,
  LoaderCircle,
  LockKeyhole,
  PanelLeftClose,
  Search,
  Settings2,
  ShieldCheck,
  Upload,
  X,
} from 'lucide-react';
import { money, request } from './api';
import type { Session } from '@supabase/auth-js';
import { auth, googleAvailable, localEmail } from './supabase';
import { callbackPath, finishGoogleSignIn } from './google';
import Projects from './Projects';
import References from './References';
import LocalLogin from './LocalLogin';
import type { BoqLine, Inspection, Mapping, Preview, SavedPreview } from './types';

type Page = 'workbench' | 'projects' | 'sources' | 'setup';
const fields: { key: keyof Mapping; label: string; required: boolean }[] = [
  { key: 'description', label: 'Description', required: true },
  { key: 'quantity', label: 'Quantity', required: true },
  { key: 'unit', label: 'Unit', required: true },
  { key: 'rate', label: 'Unit rate', required: false },
  { key: 'amount', label: 'Original amount', required: false },
];
const blankMapping: Mapping = { description: '', quantity: '', unit: '', rate: null, amount: null };

export default function App() {
  const [page, setPage] = useState<Page>(() =>
    window.location.pathname === callbackPath ? 'setup' : 'workbench',
  );
  const [finishing, setFinishing] = useState(() => window.location.pathname === callbackPath);
  const callback = useRef<Promise<string | null> | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [synthetic, setSynthetic] = useState(false);
  const [inspection, setInspection] = useState<Inspection | null>(null);
  const [mapping, setMapping] = useState<Mapping>(blankMapping);
  const [draft, setPreview] = useState<Preview | null>(null);
  const [saved, setSaved] = useState<{ preview: SavedPreview; projectName: string } | null>(null);
  const preview = saved?.preview ?? draft;
  const account = useRef<string | undefined>(undefined);
  const [sheet, setSheet] = useState('');
  const [headerRow, setHeaderRow] = useState(1);
  const [query, setQuery] = useState('');
  const [reviewOnly, setReviewOnly] = useState(false);
  const [selected, setSelected] = useState<BoqLine | null>(null);
  const [message, setMessage] = useState('');
  const [session, setSession] = useState<Session | null>(null);
  const email = session?.user.email;
  const input = useRef<HTMLInputElement>(null);
  const lastFocused = useRef<HTMLElement | null>(null);
  const openLine = (line: BoqLine) => {
    lastFocused.current = document.activeElement as HTMLElement | null;
    setSelected(line);
  };
  const closeLine = () => {
    setSelected(null);
    requestAnimationFrame(() => lastFocused.current?.focus());
  };
  const api = useQuery({
    queryKey: ['local-status'],
    queryFn: () => request('/api/v1/local/status'),
  });
  const google = useQuery({
    queryKey: ['google-provider'],
    enabled: Boolean(auth) && page === 'setup' && !session && !finishing,
    queryFn: () => googleAvailable(),
    retry: false,
    staleTime: 0,
  });

  useEffect(() => {
    if (!finishing) return;
    // React Strict Mode can subscribe twice. A PKCE code can only be exchanged once.
    callback.current ??= finishGoogleSignIn(auth);
    let active = true;
    callback.current.then((error) => {
      if (!active) return;
      setFinishing(false);
      if (error) setMessage(error);
      else setPage('projects');
    });
    return () => {
      active = false;
    };
  }, [finishing]);

  useEffect(() => {
    if (!auth) return;
    const { data } = auth.onAuthStateChange((event, session) => {
      if (account.current && account.current !== session?.user.id) {
        setSaved(null);
        setSelected(null);
        setFile(null);
        setInspection(null);
        setPreview(null);
        setSynthetic(false);
        setQuery('');
        setReviewOnly(false);
        if (input.current) input.current.value = '';
      }
      account.current = session?.user.id;
      setSession(session);
      if (event === 'SIGNED_IN' && session) {
        setPage((current) => (current === 'setup' ? 'projects' : current));
      }
    });
    return () => data.subscription.unsubscribe();
  }, []);

  const inspect = useMutation({
    mutationFn: async ({
      next,
      demo = false,
      nextSheet = '',
      nextHeader = 1,
    }: {
      next: File;
      demo?: boolean;
      nextSheet?: string;
      nextHeader?: number;
    }) => {
      setMessage('');
      setPreview(null);
      setSelected(null);
      setInspection(null);
      setFile(next);
      setSynthetic(demo);
      setHeaderRow(nextHeader);
      setSheet(nextSheet);
      const body = new FormData();
      body.append('file', next);
      body.append('header_row', String(nextHeader));
      if (nextSheet) body.append('sheet', nextSheet);
      return request<Inspection>('/api/v1/local/boq/inspect', { method: 'POST', body });
    },
    onSuccess: (result) => {
      setInspection(result);
      setSheet(result.sheet);
      // Exact-name suggestions are visible and must be confirmed by the user.
      const exact = (names: string[]) =>
        result.headers.find((h) => names.includes(h.toLowerCase())) || '';
      setMapping({
        description: exact(['description']),
        quantity: exact(['quantity']),
        unit: exact(['unit']),
        rate: exact(['unit rate']) || null,
        amount: exact(['amount']) || null,
      });
    },
  });
  const validate = useMutation({
    mutationFn: async () => {
      if (!file || !inspection) throw new Error('Select a file first.');
      const body = new FormData();
      body.append('file', file);
      body.append('sheet', inspection.sheet);
      body.append('header_row', String(inspection.header_row));
      body.append('mapping', JSON.stringify(mapping));
      return request<Preview>('/api/v1/local/boq/preview', { method: 'POST', body });
    },
    onSuccess: (result) => {
      setPreview(result);
      setSelected(null);
      setQuery('');
      setReviewOnly(false);
    },
  });
  const demo = useMutation({
    mutationFn: async () => {
      const response = await fetch('/demo-boq.csv');
      if (!response.ok) throw new Error('The sample file could not be loaded.');
      const next = new File([await response.blob()], 'demo-boq.csv', { type: 'text/csv' });
      await inspect.mutateAsync({ next, demo: true });
    },
  });
  const busy = inspect.isPending || validate.isPending || demo.isPending;
  const error = inspect.error || validate.error || demo.error;
  const mapped = Object.values(mapping).filter(Boolean);
  const mappingValid =
    Boolean(mapping.description && mapping.quantity && mapping.unit) &&
    new Set(mapped).size === mapped.length;
  const visibleLines =
    preview?.lines.filter(
      (line) =>
        (!reviewOnly || line.issues.length > 0) &&
        `${line.description} ${line.original_unit}`.toLowerCase().includes(query.toLowerCase()),
    ) || [];

  const clear = () => {
    setFile(null);
    setInspection(null);
    setPreview(null);
    setSelected(null);
    setSynthetic(false);
    setSheet('');
    setHeaderRow(1);
    setMessage('');
    inspect.reset();
    validate.reset();
    demo.reset();
    if (input.current) input.current.value = '';
  };
  const showWorkbench = (revision: typeof saved = null) => {
    setSaved(revision);
    setPage('workbench');
    setSelected(null);
    setQuery('');
    setReviewOnly(false);
    setMessage('');
  };
  const exportReport = () => {
    if (!preview) return;
    const data = {
      ...preview,
      data_kind:
        saved?.preview.data_kind ?? (synthetic ? 'synthetic_demo' : 'user_supplied_unverified'),
      exported_at: new Date().toISOString(),
      limitations: [
        ...(saved ? [] : ['Exported from the local workbench preview.']),
        'No official-rate matching or AI analysis performed.',
        'Subtotal covers calculable lines only. Review all warnings. Rates are user supplied, not verified market prices.',
      ],
    };
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }),
    );
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'constructiq-boq-review.json';
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const signIn = useMutation({
    mutationFn: async () => {
      if (!auth) throw new Error('Sign-in unavailable.');
      setMessage('');
      const { error } = await auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: window.location.origin + callbackPath },
      });
      if (error) throw error;
    },
    onError: () => setMessage('Google sign-in could not start. Check your connection and retry.'),
  });
  const signOut = useMutation({
    mutationFn: async () => {
      const result = await auth?.signOut({ scope: 'local' });
      if (result?.error) throw result.error;
      setMessage('');
    },
    onError: () => setMessage('Sign-out failed. Please retry.'),
  });

  return (
    <div className="app-shell">
      <aside className="sidebar" inert={selected ? true : undefined}>
        <a className="brand" href="/" aria-label="ConstructIQ home">
          <span className="brand-mark">
            <Building2 size={23} />
          </span>
          Construct<span>IQ</span>
        </a>
        <div className="workspace-label">
          <span className="workspace-avatar">L</span>
          <div>
            <strong>Local workspace</strong>
            <small>Colombo, Sri Lanka</small>
          </div>
          <PanelLeftClose size={16} />
        </div>
        <p className="nav-label">WORKSPACE</p>
        <nav aria-label="Main navigation">
          <button
            className={page === 'workbench' ? 'nav-item active' : 'nav-item'}
            onClick={() => setPage('workbench')}
          >
            <LayoutDashboard size={19} />
            BOQ workbench<span className="nav-badge">1</span>
          </button>
          <button
            className={page === 'projects' ? 'nav-item active' : 'nav-item'}
            onClick={() => setPage('projects')}
          >
            <FolderOpen size={19} />
            Projects
          </button>
          <button
            className={page === 'sources' ? 'nav-item active' : 'nav-item'}
            onClick={() => setPage('sources')}
          >
            <Layers3 size={19} />
            Reference sources
          </button>
          <button
            className={page === 'setup' ? 'nav-item active' : 'nav-item'}
            onClick={() => setPage('setup')}
          >
            <Settings2 size={19} />
            Workspace setup
          </button>
        </nav>
        <div className="sidebar-note">
          <ShieldCheck size={22} />
          <strong>Evidence comes first.</strong>
          <p>Keep original values. Review assumptions. Know where every number comes from.</p>
        </div>
        <div className="sidebar-bottom">
          <span className={`connection ${api.isSuccess ? 'online' : ''}`} />
          <span>
            {api.isSuccess
              ? 'Local API connected'
              : api.isPending
                ? 'Connecting to local API'
                : 'Local API unavailable'}
          </span>
          <button
            className="icon-button"
            aria-label="Retry API connection"
            onClick={() => api.refetch()}
          >
            <CircleHelp size={16} />
          </button>
        </div>
      </aside>
      <div className="main-shell" inert={selected ? true : undefined}>
        <header className="topbar">
          <div className="breadcrumb">
            Workspace <span>/</span>{' '}
            <strong>
              {page === 'workbench'
                ? 'BOQ workbench'
                : page === 'projects'
                  ? 'Projects'
                  : page === 'sources'
                    ? 'Reference sources'
                    : 'Setup'}
            </strong>
          </div>
          <div className="topbar-right">
            <span className="local-pill">LOCAL PREVIEW</span>
            <span className="profile-avatar">{email ? email[0].toUpperCase() : 'L'}</span>
          </div>
        </header>
        <main>
          {message && (
            <div role="alert" className="notice warning">
              {message}
              <button
                aria-label="Dismiss message"
                className="icon-button"
                onClick={() => setMessage('')}
              >
                <X size={16} />
              </button>
            </div>
          )}
          {page === 'workbench' && (
            <>
              <section className="page-heading">
                <div>
                  <p className="eyebrow">{saved ? 'SAVED BOQ' : 'BUILD WITH CLARITY'}</p>
                  <h1>
                    {saved
                      ? saved.projectName + ' · Revision ' + saved.preview.revision
                      : 'Your quantities. A clearer picture.'}
                  </h1>
                  <p>
                    {saved
                      ? saved.preview.filename +
                        ' · ' +
                        saved.preview.sheet +
                        ' · Header row ' +
                        saved.preview.header_row
                      : 'Inspect your BOQ, check the numbers, and prepare for a better estimate.'}
                  </p>
                </div>
                <button className="button secondary" disabled={!preview} onClick={exportReport}>
                  <ArrowDownToLine size={17} />
                  Export review
                </button>
              </section>
              <div className="notice revision-notice">
                <LockKeyhole size={17} />
                {saved ? (
                  <>
                    <span>
                      {saved.preview.data_kind === 'synthetic_demo' && (
                        <strong>Synthetic sample · </strong>
                      )}
                      Read-only revision. Original values and warnings are preserved.
                    </span>
                    <button className="button secondary" onClick={() => showWorkbench()}>
                      {draft ? 'Return to draft' : 'Prepare another BOQ'}
                    </button>
                  </>
                ) : (
                  <>
                    <span>
                      {draft?.error_rows
                        ? 'Fix source errors and validate again before saving.'
                        : 'Previews clear on refresh. Saving a revision stores all parsed columns in the selected project.'}
                    </span>
                    {draft && !draft.error_rows && (
                      <button
                        className="button primary"
                        disabled={busy}
                        onClick={() => setPage(session ? 'projects' : 'setup')}
                      >
                        {session ? 'Choose project to save' : 'Sign in to save'}
                      </button>
                    )}
                  </>
                )}
              </div>
              <section className="stats-grid" aria-label="BOQ summary">
                <Stat
                  title="BOQ lines"
                  value={preview ? String(preview.total_rows) : '—'}
                  subtitle={
                    preview
                      ? `${preview.priced_rows} lines with calculated amounts`
                      : 'Upload a file to get started'
                  }
                  icon={<FileSpreadsheet size={19} />}
                />
                <Stat
                  title="Calculated subtotal"
                  value={preview ? money(preview.calculated_subtotal) : '—'}
                  subtitle={
                    preview
                      ? `LKR · ${preview.complete_pricing ? 'all lines priced' : 'partial pricing'}`
                      : 'LKR · quantity × unit rate'
                  }
                  icon={<Building2 size={19} />}
                />
                <Stat
                  title="Needs review"
                  value={preview ? String(preview.review_rows) : '—'}
                  subtitle={
                    preview
                      ? `${preview.error_rows} rows with validation errors`
                      : 'Missing values and discrepancies'
                  }
                  icon={<ListChecks size={19} />}
                />
              </section>
              {!saved && (
                <div className="workbench-grid">
                  <section className="card upload-card">
                    <div className="section-heading">
                      <span className="step">1</span>
                      <div>
                        <h2>Bring in your BOQ</h2>
                        <p>Excel or CSV. Your original data stays intact.</p>
                      </div>
                    </div>
                    <input
                      ref={input}
                      type="file"
                      accept=".csv,.xlsx"
                      id="boq-file"
                      className="sr-only"
                      disabled={busy}
                      onChange={(event) => {
                        const next = event.target.files?.[0];
                        if (next) {
                          validate.reset();
                          demo.reset();
                          inspect.mutate({ next });
                        }
                      }}
                    />
                    <button
                      className="upload-zone"
                      disabled={busy}
                      onClick={() => input.current?.click()}
                    >
                      <span className="upload-icon">
                        {busy ? <LoaderCircle className="spin" size={25} /> : <Upload size={25} />}
                      </span>
                      <strong>
                        {busy ? 'Reading your BOQ…' : file ? file.name : 'Choose a BOQ file'}
                      </strong>
                      <span>
                        {file
                          ? 'Choose another file to replace this preview'
                          : 'Select an .xlsx or .csv file from your computer'}
                      </span>
                      <small>Up to 2 MiB · 500 rows · LKR values</small>
                    </button>
                    <div className="sample-row">
                      <span>Starting from scratch?</span>
                      <button
                        className="text-button"
                        disabled={busy}
                        onClick={() => {
                          validate.reset();
                          demo.mutate();
                        }}
                      >
                        Try the sample BOQ
                      </button>
                    </div>
                    {synthetic && (
                      <div className="demo-label">
                        SYNTHETIC DEMO · All quantities and rates are invented for testing.
                      </div>
                    )}
                    {file && (
                      <div className="file-options">
                        <label>
                          Header row
                          <input
                            type="number"
                            min="1"
                            max="20"
                            value={headerRow}
                            disabled={busy}
                            onChange={(e) => {
                              setHeaderRow(Number(e.target.value));
                              setPreview(null);
                              setSelected(null);
                            }}
                          />
                        </label>
                        {inspection && inspection.sheets.length > 1 && (
                          <label>
                            Worksheet
                            <select
                              value={sheet}
                              disabled={busy}
                              onChange={(e) => {
                                setSheet(e.target.value);
                                setPreview(null);
                                setSelected(null);
                              }}
                            >
                              {inspection.sheets.map((name) => (
                                <option key={name}>{name}</option>
                              ))}
                            </select>
                          </label>
                        )}
                        <button
                          className="button secondary compact"
                          disabled={busy || headerRow < 1 || headerRow > 20}
                          onClick={() => {
                            validate.reset();
                            inspect.mutate({
                              next: file,
                              demo: synthetic,
                              nextSheet: sheet,
                              nextHeader: headerRow,
                            });
                          }}
                        >
                          Re-read file
                        </button>
                        <button className="text-button muted" disabled={busy} onClick={clear}>
                          Clear
                        </button>
                      </div>
                    )}
                    {error && (
                      <div className="notice warning" role="alert">
                        {error.message}
                      </div>
                    )}
                  </section>
                  <section className="card mapping-card">
                    <div className="section-heading">
                      <span className="step">2</span>
                      <div>
                        <h2>Check your columns</h2>
                        <p>Confirm how your spreadsheet should be read.</p>
                      </div>
                    </div>
                    {inspection ? (
                      <>
                        <div className="mapping-list">
                          {fields.map((field) => (
                            <label className="mapping-row" key={field.key}>
                              <span>
                                {field.label}
                                {field.required && <span className="required"> *</span>}
                              </span>
                              <span className="select-wrap">
                                <select
                                  disabled={busy}
                                  value={mapping[field.key] || ''}
                                  onChange={(event) => {
                                    setMapping({
                                      ...mapping,
                                      [field.key]:
                                        event.target.value || (field.required ? '' : null),
                                    });
                                    setPreview(null);
                                    setSelected(null);
                                    validate.reset();
                                  }}
                                >
                                  <option value="">
                                    {field.required ? 'Select column' : 'Not provided'}
                                  </option>
                                  {inspection.headers.map((header) => (
                                    <option key={header}>{header}</option>
                                  ))}
                                </select>
                                <ChevronDown size={14} />
                              </span>
                            </label>
                          ))}
                        </div>
                        <button
                          className="button primary full"
                          disabled={
                            !mappingValid ||
                            busy ||
                            headerRow !== inspection.header_row ||
                            sheet !== inspection.sheet
                          }
                          onClick={() => validate.mutate()}
                        >
                          {validate.isPending ? (
                            <LoaderCircle className="spin" size={17} />
                          ) : (
                            <CheckCheck size={17} />
                          )}
                          Confirm columns & validate
                        </button>
                        <p className="fine-print">
                          Exact header matches are suggested. Check them before continuing.
                        </p>
                      </>
                    ) : (
                      <div className="mapping-empty">
                        <ListChecks size={34} />
                        <strong>A good estimate starts with good data.</strong>
                        <p>Your columns will appear here after you choose a file.</p>
                        <div className="mapping-placeholder">
                          <span>Description</span>
                          <span>Quantity</span>
                          <span>Unit</span>
                        </div>
                      </div>
                    )}
                  </section>
                </div>
              )}
              {inspection && !preview && (
                <section className="card raw-preview">
                  <div className="section-heading">
                    <FileSpreadsheet size={20} />
                    <div>
                      <h2>Original file preview</h2>
                      <p>
                        {inspection.row_count} data rows in {inspection.sheet} · First{' '}
                        {inspection.sample.length} shown
                      </p>
                    </div>
                  </div>
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          {inspection.headers.map((h) => (
                            <th key={h}>{h}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {inspection.sample.map((row, index) => (
                          <tr key={index}>
                            {inspection.headers.map((h) => (
                              <td key={h}>{row[h] || '—'}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
              <section className="card lines-card">
                <div className="lines-header">
                  <div className="section-heading">
                    <span className="step">3</span>
                    <div>
                      <h2>
                        Review line items{' '}
                        {preview && <span className="count-badge">{preview.total_rows}</span>}
                      </h2>
                      <p>
                        {preview
                          ? 'Calculated from your values. No reference rates have been applied.'
                          : 'A transparent view of every quantity, unit and amount.'}
                      </p>
                    </div>
                  </div>
                  {preview && (
                    <div className="table-tools">
                      <label className="search">
                        <Search size={16} />
                        <input
                          aria-label="Search line items"
                          placeholder="Find an item…"
                          value={query}
                          onChange={(e) => setQuery(e.target.value)}
                        />
                      </label>
                      <label className="review-filter">
                        <input
                          type="checkbox"
                          checked={reviewOnly}
                          onChange={(e) => setReviewOnly(e.target.checked)}
                        />
                        Needs review
                      </label>
                    </div>
                  )}
                </div>
                {preview ? (
                  <>
                    <div className="table-scroll">
                      <table className="lines-table">
                        <thead>
                          <tr>
                            <th>ROW</th>
                            <th>DESCRIPTION</th>
                            <th>QUANTITY</th>
                            <th>UNIT</th>
                            <th>UNIT RATE · LKR</th>
                            <th>CALCULATED · LKR</th>
                            <th>STATUS</th>
                          </tr>
                        </thead>
                        <tbody>
                          {visibleLines.map((line) => (
                            <tr key={line.row_number}>
                              <td className="row-number">{line.row_number}</td>
                              <td>
                                <button className="line-description" onClick={() => openLine(line)}>
                                  {line.description || '(Missing description)'}
                                </button>
                              </td>
                              <td className="numeric">{line.quantity ?? '—'}</td>
                              <td>{line.normalized_unit || line.original_unit || '—'}</td>
                              <td className="numeric">{money(line.unit_rate)}</td>
                              <td className="numeric strong">{money(line.calculated_amount)}</td>
                              <td>
                                <button
                                  className={`status-pill ${line.issues.length ? 'review' : 'valid'}`}
                                  onClick={() => openLine(line)}
                                >
                                  {line.issues.length ? (
                                    `${line.issues.length} to review`
                                  ) : (
                                    <>
                                      <Check size={12} />
                                      Validated
                                    </>
                                  )}
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      {visibleLines.length === 0 && (
                        <p className="empty-filter">No lines match these filters.</p>
                      )}
                    </div>
                    <div className="table-footer">
                      <span>
                        {visibleLines.length} of {preview.total_rows} lines · Click an item to
                        inspect original values.
                      </span>
                      <strong>
                        {preview.complete_pricing ? 'Calculated subtotal' : 'Partial subtotal'}{' '}
                        <span>LKR {money(preview.calculated_subtotal)}</span>
                      </strong>
                    </div>
                    <div className="report-note">
                      {preview.complete_pricing
                        ? 'All lines have calculable amounts.'
                        : `${preview.total_rows - preview.priced_rows} line(s) excluded because values are missing or invalid.`}{' '}
                      Review warnings before using these figures. Tax and delivery are not added.
                    </div>
                  </>
                ) : (
                  <div className="empty-lines">
                    <span className="empty-icon">
                      <FolderOpen size={31} />
                    </span>
                    <h3>A clearer BOQ starts here</h3>
                    <p>
                      Choose a file and confirm your columns to see line items,
                      <br />
                      calculated amounts, and anything that needs a second look.
                    </p>
                    <button
                      className="text-button"
                      disabled={busy}
                      onClick={() => input.current?.click()}
                    >
                      Choose your first BOQ
                    </button>
                  </div>
                )}
              </section>
              <div className="bottom-note">
                <ShieldCheck size={16} />
                Decision support for Sri Lankan construction. Every estimate deserves a qualified
                review.
              </div>
            </>
          )}
          {page === 'sources' && (
            <References key={session?.user.id ?? 'local'} lines={preview?.lines ?? []} />
          )}
          {page === 'projects' &&
            (session ? (
              <Projects
                key={session.user.id}
                userId={session.user.id}
                token={session.access_token}
                workbench={{
                  draft:
                    !busy && draft && file && inspection
                      ? { preview: draft, file, headerRow: inspection.header_row, synthetic }
                      : null,
                  open: (preview, projectName) => showWorkbench({ preview, projectName }),
                  goToWorkbench: () => showWorkbench(),
                }}
              />
            ) : (
              <section className="card setup-card">
                <FolderOpen size={27} />
                <h1>Projects</h1>
                <p>Sign in to create an organization and reopen its saved projects.</p>
                <button className="button primary" onClick={() => setPage('setup')}>
                  Go to sign-in
                </button>
              </section>
            ))}
          {page === 'setup' && (
            <>
              <section className="page-heading">
                <div>
                  <p className="eyebrow">LOCAL FOUNDATION</p>
                  <h1>A workspace you can build on.</h1>
                  <p>Manage sign-in and access to your organizations.</p>
                </div>
              </section>
              <div className="setup-grid">
                <section className="card setup-card">
                  <ShieldCheck size={27} />
                  <h2>Workspace account</h2>
                  <p>
                    {localEmail
                      ? 'For local email sign-in, use a test address and a unique password of at least eight characters. No email is sent.'
                      : auth
                        ? 'Use Google to access your projects.'
                        : 'Run npm run projects:start and restart the development server to enable local sign-in.'}
                  </p>
                  {finishing ? (
                    <p role="status">Completing Google sign-in…</p>
                  ) : session ? (
                    <>
                      <p>Signed in as {email || session.user.id}</p>
                      <button
                        className="button secondary"
                        disabled={signOut.isPending}
                        onClick={() => signOut.mutate()}
                      >
                        Sign out
                      </button>
                    </>
                  ) : (
                    <>
                      {localEmail && <LocalLogin />}
                      {google.data && (
                        <>
                          <p className="fine-print">
                            Google opens in this tab. Unsaved BOQ previews will be lost.
                          </p>
                          <button
                            className="button primary"
                            disabled={signIn.isPending}
                            onClick={() => signIn.mutate()}
                          >
                            Continue with Google
                          </button>
                        </>
                      )}
                      {localEmail && google.data === false && (
                        <p className="fine-print">
                          Google sign-in is not configured on this computer.
                        </p>
                      )}
                      {google.isError && (
                        <button className="button secondary" onClick={() => google.refetch()}>
                          Retry Google availability check
                        </button>
                      )}
                    </>
                  )}
                  <p className="fine-print">
                    Open a project to save a validated BOQ or review earlier revisions.
                  </p>
                </section>
                <section className="card setup-card">
                  <Settings2 size={27} />
                  <h2>Build status</h2>
                  <ul className="build-status">
                    <li>
                      <Check size={16} />
                      Local BOQ inspection and validation
                    </li>
                    <li>
                      <Check size={16} />
                      Deterministic calculations and JSON export
                    </li>
                    <li>
                      <Check size={16} />
                      Project storage and organization permissions
                    </li>
                    <li>
                      <span className="pending-dot" />
                      Official data verification and quotation comparison — planned
                    </li>
                    <li>
                      <span className="pending-dot" />
                      LangGraph analysis and review — planned
                    </li>
                  </ul>
                  <p className="fine-print">
                    Cloud deployment is deferred. Nothing is published from this workspace.
                  </p>
                </section>
              </div>
            </>
          )}
        </main>
      </div>
      {selected && (
        <div className="drawer-backdrop" onClick={closeLine}>
          <section
            className="detail-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Line item details"
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => {
              if (e.key === 'Escape') closeLine();
              // Close is the only interactive control in this read-only dialog.
              if (e.key === 'Tab') e.preventDefault();
            }}
          >
            <button
              autoFocus
              className="icon-button close-drawer"
              aria-label="Close line details"
              onClick={closeLine}
            >
              <X size={22} />
            </button>
            <p className="eyebrow">SOURCE ROW {selected.row_number}</p>
            <h2>{selected.description || 'Missing description'}</h2>
            <p className="detail-meta">
              {preview?.filename} · {preview?.sheet}
            </p>
            <h3>Validation</h3>
            {selected.issues.length ? (
              <ul className="issue-list">
                {selected.issues.map((issue, i) => (
                  <li key={i} className={issue.severity}>
                    <strong>{issue.severity === 'error' ? 'Error' : 'Review'}</strong>
                    {issue.message}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="notice">
                Required fields and arithmetic passed validation. This does not verify the rate
                against an official source.
              </p>
            )}
            <h3>Original cells</h3>
            <dl className="original-values">
              {Object.entries(selected.original).map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{value || '(empty)'}</dd>
                </div>
              ))}
            </dl>
            <h3>Calculation</h3>
            <p className="calculation">
              {selected.quantity ?? '?'} × {selected.unit_rate ?? '?'} ={' '}
              {money(selected.calculated_amount)}
            </p>
            <p className="fine-print">
              LKR · rounded per line to two decimal places using ROUND_HALF_UP. Original values are
              retained.
            </p>
            <h3>File fingerprint</h3>
            <code className="fingerprint">{preview?.sha256}</code>
          </section>
        </div>
      )}
    </div>
  );
}

function Stat({
  title,
  value,
  subtitle,
  icon,
}: {
  title: string;
  value: string;
  subtitle: string;
  icon: React.ReactNode;
}) {
  return (
    <div className="stat-card">
      <div className="stat-top">
        <span>{title}</span>
        {icon}
      </div>
      <strong>{value}</strong>
      <small>{subtitle}</small>
    </div>
  );
}
