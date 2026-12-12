// secret-guard: 비밀 파일(.env, .credentials.json, 개인 키)의 내용이 대화로 들어오는 것을 막는다. 이 파일은 호스트 연결만 둔다.
// 규칙은 secret-rules.ts 에 있다 (정본: packs/agent-guard/src/secret-rules.ts, 같음 시험: tests/test_guard_rules_copy.py).

import type { Register } from 'claude-code'
import { clewShCommands } from './clew-sh'
import { secretInCommand, secretPath } from './secret-rules'

// 거부 문구는 packs/agent-guard/src/worker.ts 의 secretDeny 와 같아야 한다 (같음 시험이 비교한다).
const secretDeny = (name: string) => ({
  deny: `✗ secret-guard 막음 · ${name}\n이유   비밀 파일의 내용이 대화와 기록에 남습니다\n대신   필요한 값의 이름만 사용자에게 묻거나, .example 파일을 읽으세요\n재시도 사용자가 이 파일을 읽으라고 직접 요청한 경우에만 사용자에게 직접 열어 보라고 안내하세요`,
})

export const register: Register = on => {
  on('tool.call', { tool: 'Read' }, ($, e, next) => {
    const hit = secretPath(String((e as any).file_path ?? ''))
    return hit === null ? next(e) : secretDeny(hit)
  })
  on('tool.call', { tool: 'Grep' }, ($, e, next) => {
    const hit = secretPath(String((e as any).path ?? ''))
    return hit === null ? next(e) : secretDeny(hit)
  })
  const shell = (e: any, next: any) => {
    const hit = secretInCommand(String(e.command ?? ''))
    return hit === null ? next(e) : secretDeny(hit)
  }
  on('tool.call', { tool: 'Bash' }, ($, e, next) => shell(e, next))
  on('tool.call', { tool: 'PowerShell' }, ($, e, next) => shell(e, next))
  const clewSh = (e: any, next: any) => {
    const hit = clewShCommands(e).map(secretInCommand).find(name => name !== null)
    return hit === undefined ? next(e) : secretDeny(hit as string)
  }
  on('tool.call', { tool: 'mcp__clew-sh__run' }, ($, e, next) => clewSh(e, next))
  on('tool.call', { tool: 'mcp__clew-sh__run_batch' }, ($, e, next) => clewSh(e, next))
  on('tool.call', { tool: 'mcp__clew-sh__session' }, ($, e, next) => clewSh(e, next))
}
