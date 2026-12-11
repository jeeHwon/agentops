import { Alert, Empty, Table, TableCell, TableHeader, TableRow, TableSkeleton, Tag, type TagColors, Typography } from '@databricks/design-system';
import type { ReactNode } from 'react';

// Pieces every screen uses the same way.

export function StatusTag({ map, value, id }: { map: Record<string, [string, TagColors]>; value: string; id: string }) {
  const [label, color] = map[value] || [value, 'default' as TagColors];
  return (
    <Tag componentId={id} color={color}>
      {label}
    </Tag>
  );
}

/** `widths`: the maxWidth of each column (undefined: share the rest); `multiline`: long cells wrap. */
export function SimpleTable({ id, heads, rows, empty, widths = [], multiline = false }: {
  id: string; heads: string[]; rows: ReactNode[][]; empty: string; widths?: (number | undefined)[]; multiline?: boolean;
}) {
  if (!rows.length) return <Empty description={empty} />;
  const style = (j: number) => (widths[j] ? { maxWidth: widths[j] } : undefined);
  return (
    <Table>
      <TableRow isHeader>
        {heads.map((h, j) => (
          <TableHeader key={h} componentId={`${id}.col`} style={style(j)}>
            {h}
          </TableHeader>
        ))}
      </TableRow>
      {rows.map((cells, i) => (
        <TableRow key={i}>
          {cells.map((c, j) => (
            <TableCell key={j} style={style(j)} multiline={multiline}>
              {c}
            </TableCell>
          ))}
        </TableRow>
      ))}
    </Table>
  );
}

export function Loaded<T>({ load, children }: { load: { data: T | null; error: string | null; loading: boolean }; children: (data: T) => ReactNode }) {
  if (load.error) return <Alert componentId="aops.load.error" type="error" message="불러오지 못했습니다" description={load.error} closable={false} />;
  if (!load.data) return <TableSkeleton lines={4} />;
  return <>{children(load.data)}</>;
}

// One margin on every screen: 24px from the content card. A page of our own pads itself (Page); a DuBois layout
// (ListPageContent, DetailsPageContent) pads 8px inside, so it sits in a 16px frame (Framed).
export function Page({ children }: { children: ReactNode }) {
  return <div css={{ padding: 'var(--db-space-6)', overflow: 'auto', height: '100%', boxSizing: 'border-box' }}>{children}</div>;
}

export function Framed({ children }: { children: ReactNode }) {
  return (
    <div css={{ padding: 'var(--db-space-4)', height: '100%', boxSizing: 'border-box', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      {children}
    </div>
  );
}

export const enc = encodeURIComponent;

/** 1.2K, 3.4M: token counts at a glance (the exact number is in the title). */
export function compact(n: number | null | undefined): string {
  if (n == null) return '–';
  const abs = Math.abs(n);
  if (abs >= 1e9) return `${(n / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${(n / 1e3).toFixed(1)}K`;
  return String(Math.round(n));
}

/** A number with its label, the way workspace overview pages show a KPI. */
export function Stat({ label, value, title }: { label: string; value: ReactNode; title?: string }) {
  return (
    <div
      title={title}
      css={{ border: '1px solid var(--db-border-base)', borderRadius: 'var(--db-shape-container-small)', padding: 'var(--db-space-3) var(--db-space-4)', minWidth: 128 }}
    >
      <Typography.Text color="secondary">{label}</Typography.Text>
      <div css={{ fontSize: 'var(--db-font-size-lg, 18px)', fontWeight: 600, marginTop: 'var(--db-space-1)' }}>{value}</div>
    </div>
  );
}
