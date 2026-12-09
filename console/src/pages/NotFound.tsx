import { Button, Empty } from '@databricks/design-system';

import { go } from '../router';

export function NotFound(): JSX.Element {
  return (
    <div css={{ padding: 'var(--db-space-8)' }}>
      <Empty
        title="없는 화면입니다"
        description="주소를 확인하세요."
        button={
          <Button componentId="aops.notfound.home" onClick={() => go('#/agents')}>
            에이전트로
          </Button>
        }
      />
    </div>
  );
}
