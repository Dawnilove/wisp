import { expect, test } from 'claude-code/testing'

import { secretInCommand, secretPath } from './secret-rules'

test('비밀 파일 경로를 알아본다', () => {
  expect(secretPath('C:\\proj\\.env')).toBe('.env')
  expect(secretPath('/proj/.env.local')).toBe('.env.local')
  expect(secretPath('/home/me/.claude/.credentials.json')).toBe('.credentials.json')
  expect(secretPath('/home/me/.ssh/id_ed25519')).toBe('id_ed25519')
  expect(secretPath('/proj/server.pem')).toBe('server.pem')
  expect(secretPath('C:\\proj\\.env.')).toBe('.env')
  expect(secretPath('C:\\proj\\.env ')).toBe('.env')
  expect(secretPath('C:\\proj\\.env::$DATA')).toBe('.env')
  expect(secretPath('C:\\proj\\server.pem::$DATA')).toBe('server.pem')
  expect(secretPath('C:\\.env')).toBe('.env')
})

test('예시·일반 파일은 막지 않는다', () => {
  expect(secretPath('C:\\')).toBe(null)
  expect(secretPath('C:')).toBe(null)
  expect(secretPath('/proj/.env.example')).toBe(null)
  expect(secretPath('/proj/.env.sample')).toBe(null)
  expect(secretPath('/proj/id_ed25519.pub')).toBe(null)
  expect(secretPath('/proj/environment.ts')).toBe(null)
  expect(secretPath('')).toBe(null)
})

test('셸 명령에서 비밀 파일 읽기를 찾는다', () => {
  expect(secretInCommand('cat .env')).toBe('.env')
  expect(secretInCommand('Get-Content C:\\home\\me\\.claude\\.credentials.json')).toBe('.credentials.json')
  expect(secretInCommand('type "secrets\\.env.production"')).toBe('.env.production')
  expect(secretInCommand('cat .env.example')).toBe(null)
  expect(secretInCommand('slice .env:1-10')).toBe('.env')
  expect(secretInCommand('ls -la')).toBe(null)
  // 정규식 검색 패턴(\.env)은 경로가 아니다
  expect(secretInCommand('grep "\\.env" README.md')).toBe(null)
})

test('clew-sh MCP 의 명령도 Bash 처럼 비밀 파일 읽기를 거부한다', async ($, on) => {
  on('tool.call', () => ({ result: {} }) as any)
  for (const input of [
    { tool: 'mcp__clew-sh__run', cmd: 'cat .env' },
    { tool: 'mcp__clew-sh__run_batch', cmds: ['ls', 'cat .env'] },
    { tool: 'mcp__clew-sh__run_batch', jobs: [{ id: 'a', cmd: 'cat .env' }] },
    { tool: 'mcp__clew-sh__session', action: 'write', id: 's1', input: 'cat .env\n' },
  ]) {
    expect(JSON.stringify(await ($.tool as any).call(input))).toContain('secret-guard 막음')
  }
  const ok = await ($.tool as any).call({ tool: 'mcp__clew-sh__run', cmd: 'ls' })
  expect(JSON.stringify(ok)).not.toContain('secret-guard')
})

test('Grep 으로 비밀 파일을 지정하면 거부되고 예시·폴더는 지나간다', async ($, on) => {
  on('tool.call', () => ({ result: {} }) as any)
  const denied: any = await ($.tool as any).call({ tool: 'Grep', path: 'C:\\proj\\.env', pattern: 'SECRET' })
  expect(JSON.stringify(denied)).toContain('secret-guard 막음')
  const example: any = await ($.tool as any).call({ tool: 'Grep', path: 'C:\\proj\\.env.example', pattern: 'SECRET' })
  expect(JSON.stringify(example)).not.toContain('secret-guard')
  const folder: any = await ($.tool as any).call({ tool: 'Grep', path: 'C:\\proj\\src', pattern: 'SECRET' })
  expect(JSON.stringify(folder)).not.toContain('secret-guard')
})
