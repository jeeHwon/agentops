import { Alert, Empty, Table, TableCell, TableHeader, TableRow, TableSkeleton, Tag, type TagColors } from '@databricks/design-system';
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

export function Page({ children }: { children: ReactNode }) {
  return <div css={{ padding: 'var(--db-space-6) var(--db-space-8)', overflow: 'auto', height: '100%', boxSizing: 'border-box' }}>{children}</div>;
}

export const enc = encodeURIComponent;
