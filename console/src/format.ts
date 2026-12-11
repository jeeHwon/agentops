import type { TagColors } from '@databricks/design-system';

// Small shared wording and formatting, so every screen says a thing the same way.
export const KIND: Record<string, string> = { skill: '스킬 기반', code: '코드 기반', no_code: '노코드' };

export function when(value?: string | null): string {
  if (!value) return '–';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  const now = new Date();
  const time = d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
  if (d.toDateString() === now.toDateString()) return `오늘 ${time}`;
  return `${d.toLocaleDateString('ko-KR', { month: 'numeric', day: 'numeric' })} ${time}`;
}


export const EVENT: Record<string, string> = {
  create: '만들기', register: '등록', evaluate: '평가', validate: '검사', gate_requested: '배포 요청', gate_approved: '승인',
  gate_rejected: '반려', gate_canceled: '취소', deploy: '운영 반영', rollback: '되돌리기', promote: '권한', load: '가져오기', git: 'Git',
  archive: '보관', unarchive: '보관 풀기', owner_change: '담당자·승인자 변경', collaborators: '협업자 변경', dev_deploy: '개발 배포', policy_change: '정책 변경',
};

export const VERSION_STATUS: Record<string, [string, TagColors]> = {
  production: ['운영', 'lime'], registered: ['등록됨', 'default'], retired: ['이전', 'default'],
};

export const GATE_STATUS: Record<string, [string, TagColors]> = {
  validating: ['평가 중', 'indigo'], pending_approval: ['승인 대기', 'lemon'], approved: ['승인됨', 'lime'], rejected: ['반려', 'coral'],
  canceled: ['취소', 'charcoal'], deploying: ['배포 중', 'indigo'],
};

export const RUN_STATUS: Record<string, [string, TagColors]> = {
  passed: ['통과', 'lime'], failed: ['실패', 'coral'], error: ['오류', 'coral'], stale: ['다시 필요', 'lemon'], running: ['진행 중', 'indigo'],
  queued: ['대기', 'default'], succeeded: ['성공', 'lime'],
};

export const LEVEL: Record<string, string> = {
  low: '낮음', medium: '보통', high: '높음', public: '공개', internal: '사내', confidential: '기밀', personal: '개인정보',
};
