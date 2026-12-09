import { Alert, Button, Header, Input, KeyValueList, KeyValueListItem, TableSkeleton, Typography } from '@databricks/design-system';
import { useEffect, useState } from 'react';

import { post } from '../api';
import { RUN_STATUS } from '../format';
import { Page, SimpleTable, StatusTag } from '../ui';

// Genie 점검: any Genie space against the no-code definition rules, now (nothing is recorded).

interface GenieRule {
  id: string;
  level: string;
  passed: boolean;
  message: string;
  fix?: string | null;
}

interface GenieResult {
  space_id: string;
  title?: string | null;
  status: string;
  score: number;
  tables: string[];
  rules: GenieRule[];
}

const spaceId = (v: string) => (v.match(/[0-9a-f]{32}/) || [''])[0];

export function GenieCheckPage({ space }: { space?: string | null }): JSX.Element {
  const [value, setValue] = useState(space || '');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<GenieResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async (v = value) => {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await post<GenieResult>('/no-code/checks', { space_id: spaceId(v) }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    if (space && spaceId(space)) run(space);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const failed = result?.rules.filter((r) => !r.passed) || [];
  return (
    <Page>
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-6)', maxWidth: 960 }}>
        <Header title="Genie 점검" />
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-2)' }}>
          <div css={{ display: 'flex', gap: 'var(--db-space-2)', maxWidth: 640 }}>
            <Input componentId="aops.genie.space" placeholder="Genie 스페이스 주소나 ID" value={value} onChange={(e) => setValue(e.target.value)} onPressEnter={() => spaceId(value) && run()} />
            <Button componentId="aops.genie.run" type="primary" loading={busy} disabled={!spaceId(value)} onClick={() => run()}>
              점검
            </Button>
          </div>
          <Typography.Text color="secondary">노코드 정의 규칙으로 봅니다. 기록하지 않습니다.</Typography.Text>
        </div>
        {error && <Alert componentId="aops.genie.error" type="error" closable={false} message="점검하지 못했습니다" description={error} />}
        {busy && <TableSkeleton lines={5} />}
        {result && (
          <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
            <div css={{ display: 'flex', gap: 'var(--db-space-2)', alignItems: 'center' }}>
              <Typography.Title level={3} withoutMargins>
                {result.title || result.space_id}
              </Typography.Title>
              <StatusTag id="aops.genie.status" map={RUN_STATUS} value={result.status} />
            </div>
            <KeyValueList layout="horizontal" aria-label="점검 결과">
              <KeyValueListItem label="준수율">{Math.round(result.score * 100)}%</KeyValueListItem>
              <KeyValueListItem label="데이터 소스">{result.tables.join(', ') || '–'}</KeyValueListItem>
            </KeyValueList>
            {failed.length ? (
              <SimpleTable
                id="aops.genie.rules"
                heads={['수준', '내용', '고치는 곳']}
                widths={[80, undefined, 280]}
                multiline
                empty=""
                rows={failed.map((r) => [r.level === 'ERROR' ? '오류' : '경고', r.message, <Typography.Text color="secondary">{r.fix || ''}</Typography.Text>])}
              />
            ) : (
              <Alert componentId="aops.genie.ok" type="success" closable={false} message={`규칙 ${result.rules.length}개를 모두 지킵니다`} />
            )}
          </div>
        )}
      </div>
    </Page>
  );
}
