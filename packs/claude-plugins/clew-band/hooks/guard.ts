// edit-guard: 파일을 조용히 깨뜨리는 명령을 실행 전에 거부한다. 이 파일은 호스트 연결만 둔다.
// 규칙은 edit-rules.ts 에 있다 (정본: packs/agent-guard/src/edit-rules.ts, 같음 시험: tests/test_guard_rules_copy.py).
// 호스트가 소스에서 on(...) 을 읽으므로 literal 로 쓴다.

import type { Register } from 'claude-code'
import { clewShCommands } from './clew-sh'
import { corruptReason } from './edit-rules'

// 거부 문구는 packs/agent-guard/src/worker.ts 의 editDeny 와 같아야 한다 (같음 시험이 비교한다).
const editDeny = (reason: string) =>
  `✗ edit-guard 막음 · ${reason}\n이유   파일을 조용히 깨뜨릴 수 있는 명령입니다\n대신   Edit 또는 Write 도구로 수정한 뒤 결과를 확인하세요\n재시도 사용자가 이 방식을 직접 요청한 경우에만 다시 시도하세요`

function guard(e: any, next: any, tool: 'Bash' | 'PowerShell') {
  const corrupt = corruptReason(String(e.command ?? ''), tool)
  return corrupt === null ? next(e) : { deny: editDeny(corrupt) }
}

// clew-sh 는 POSIX 셸 문법이라 Bash 규칙을 쓴다
function guardClewSh(e: any, next: any) {
  const corrupt = clewShCommands(e).map(command => corruptReason(command, 'Bash')).find(reason => reason !== null)
  return corrupt === undefined ? next(e) : { deny: editDeny(corrupt as string) }
}

export const register: Register = on => {
  on('tool.call', { tool: 'Bash' }, ($, e, next) => guard(e, next, 'Bash'))
  on('tool.call', { tool: 'PowerShell' }, ($, e, next) => guard(e, next, 'PowerShell'))
  on('tool.call', { tool: 'mcp__clew-sh__run' }, ($, e, next) => guardClewSh(e, next))
  on('tool.call', { tool: 'mcp__clew-sh__run_batch' }, ($, e, next) => guardClewSh(e, next))
  on('tool.call', { tool: 'mcp__clew-sh__session' }, ($, e, next) => guardClewSh(e, next))
}
