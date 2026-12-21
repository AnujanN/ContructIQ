export interface Inspection {
  filename: string;
  sha256: string;
  sheet: string;
  sheets: string[];
  header_row: number;
  headers: string[];
  row_count: number;
  sample: Record<string, string>[];
}

export interface Mapping {
  description: string;
  quantity: string;
  unit: string;
  rate: string | null;
  amount: string | null;
}

export interface BoqLine {
  row_number: number;
  description: string;
  original: Record<string, string>;
  quantity: string | null;
  original_unit: string;
  normalized_unit: string | null;
  unit_rate: string | null;
  original_amount: string | null;
  calculated_amount: string | null;
  issues: { field: string; severity: 'error' | 'warning'; message: string }[];
}

export interface Preview {
  filename: string;
  sha256: string;
  sheet: string;
  currency: string;
  parser_version: string;
  formula_version: string;
  mapping: Mapping;
  lines: BoqLine[];
  total_rows: number;
  priced_rows: number;
  review_rows: number;
  error_rows: number;
  calculated_subtotal: string;
  original_amount_subtotal: string;
  original_amount_rows: number;
  complete_pricing: boolean;
  persisted: boolean;
}

export interface Draft {
  file: File;
  headerRow: number;
  preview: Preview;
  synthetic: boolean;
}

export interface SavedPreview extends Preview {
  id: string;
  project_id: string;
  revision: number;
  header_row: number;
  data_kind: 'synthetic_demo' | 'user_supplied_unverified';
}
