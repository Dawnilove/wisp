import { expect, test } from 'claude-code/testing'

import { corruptReason } from './edit-rules'

// 따옴표 안의 글자와 heredoc 본문은 명령이 아니다 (오탐).
test('따옴표 안과 heredoc 본문의 글자에는 걸리지 않는다', () => {
  expect(corruptReason('git commit -m "docs: sed -i 사용법 설명"', 'Bash')).toBeNull()
  expect(corruptReason('python3 -c "import sys; sys.stdout.write(open(a).read())"', 'Bash')).toBeNull()
  expect(corruptReason('psql <<EOF > /dev/null\nselect 1;\nEOF', 'Bash')).toBeNull()
})

// 새던 명령은 잡힌다 (미탐).
test('새던 명령을 잡는다', () => {
  expect(corruptReason("sed -ie 's/a/b/' x", 'Bash')).toBe('sed -i')
  expect(corruptReason('tee a.txt <<EOF\nhi\nEOF', 'Bash')).toBe('heredoc 으로 파일 쓰기')
  expect(corruptReason("python -c \"p=open('a').read().replace('x','y'); open('a','w').write(p)\"", 'PowerShell')).toBe('python 문자열 치환 후 덮어쓰기')
  expect(corruptReason("(Get-Content a) -creplace 'a','b' | Set-Content a", 'PowerShell')).toBe('PowerShell 문자열 치환 후 덮어쓰기')
  expect(corruptReason('bash -c "sed -i s/a/b/ x"', 'Bash')).toBe('sed -i')
})

test('clew-sh MCP 의 sed -i 도 거부된다', async ($, on) => {
  on('tool.call', () => ({ result: {} }) as any)
  const denied: any = await ($.tool as any).call({ tool: 'mcp__clew-sh__run', cmd: "sed -i 's/a/b/' x" })
  expect(JSON.stringify(denied)).toContain('edit-guard 막음')
})

// 호스트 연결: 도구 호출이 실제로 거부되는지 본다.
test('Bash 의 sed -i 는 거부되고 일반 명령은 지나간다', async ($, on) => {
  on('tool.call', () => ({ result: {} }) as any)
  const denied: any = await ($.tool as any).call({ tool: 'Bash', command: "sed -i 's/a/b/' x" })
  expect(JSON.stringify(denied)).toContain('edit-guard 막음')
  const ok: any = await ($.tool as any).call({ tool: 'Bash', command: 'ls' })
  expect(JSON.stringify(ok)).not.toContain('edit-guard')
})
