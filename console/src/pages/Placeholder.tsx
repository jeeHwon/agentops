import { Empty } from '@databricks/design-system';

import type { Route } from '../router';

export function Placeholder({ route }: { route: Route }): JSX.Element {
  return (
    <div css={{ padding: 'var(--db-space-8)' }}>
      <Empty title="준비 중인 화면" description={`#/${route.parts.join('/')} 화면은 아직 옮기는 중입니다.`} />
    </div>
  );
}
