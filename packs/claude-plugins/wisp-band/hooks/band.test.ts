import { expect, test } from 'claude-code/testing'

import { barsOf, fit, fmtDur, gauge } from './band'

test('게이지와 추이 막대와 시간 글자', () => {
  expect(gauge(50)).toEqual(['▰▰▰', '▱▱▱'])
  expect(gauge(0)).toEqual(['', '▱▱▱▱▱▱'])
  expect(gauge(100)).toEqual(['▰▰▰▰▰▰', ''])
  expect(barsOf([0, 50, 100])).toBe('▂▅█')
  expect(fmtDur(11_000)).toBe('11초')
  expect(fmtDur(125_000)).toBe('2분 05초')
})

test('좁으면 번호가 큰 칸부터 숨기고, 이상 칸은 마지막까지 남긴다', () => {
  const segs = [
    { prio: 2, label: '하위', value: '0' },
    { prio: 3, label: '컨텍스트', bar: 90, value: '✗ 90%', level: 'err' as const },
    { prio: 5, label: '턴', value: '11초' },
    { prio: 7, label: '캐시', value: '50분' },
  ]
  expect(fit(segs, 200).map(s => s.prio)).toEqual([2, 3, 5, 7])
  expect(fit(segs, 40).map(s => s.prio)).toEqual([2, 3]) // 캐시 · 턴부터 빠진다
  expect(fit(segs, 10).map(s => s.prio)).toEqual([3]) // 이상 칸은 남는다
})

// ---- 컴팩트 전 인계 (상태 compacting) ----------------------------------------------------------
type On = Parameters<Extract<Parameters<typeof test>[1], (...args: never[]) => unknown>>[1]
const START = { cwd: '/', surface: 'desktop', isInteractive: true } as const
const HANDOFF_PROMPT = { text: '/handoff compact', origin: { kind: 'plugin', name: 'wisp-band' } } as const
const turnOf = ($: any) => (answer: string) => $.turn.complete({ answer, reason: 'answer', durationMs: 1, isAborted: false, turnId: 't' } as any)
const COMPACTED = { messages: [{ role: 'user', text: '요약', toolUses: [] }] } as any

// 가짜 호스트: 컨텍스트 값, /handoff 명령, 알림을 가진다. clock.after 는 바로 부른다.
function fakeHost(on: On, percent = 10, clock = () => Date.now()) {
  const seen = { ran: [] as string[], toasts: [] as string[], compacts: [] as any[] }
  on('session.usage', () => ({ value: { context: { tokens: percent, window: 100 } } }) as any)
  on('agent.list', () => ({ value: [] }) as any)
  on('clock.now', () => ({ value: clock() }))
  on('clock.every', () => ({ value: {} }) as any)
  on('clock.after', () => ({ value: {} }) as any)
  on('command.list', () => ({ value: [{ name: 'wisp:handoff' }] }) as any)
  on('command.run', { command: 'wisp:handoff' } as any, (_: any, e: any) => {
    seen.ran.push(e.args)
    return { text: undefined } as any
  })
  on('ui.toast', (_, e: any) => {
    seen.toasts.push(e.text)
    return { value: {} } as any
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('prompt.submit', (_, e: any) => ({ text: e.text }))
  on('turn.complete', (_, e: any) => ({ text: e.answer }))
  return seen
}
declare function setTimeout(callback: (...args: any[]) => void, ms: number): unknown
const wait = () => new Promise(r => setTimeout(r, 10))

test('컴팩트 수동: /compact 는 인계를 먼저 쓰고, 인계 턴이 끝난 뒤의 컴팩트는 manual 로 와도 다시 가로채지 않는다', async ($, on) => {
  const seen = fakeHost(on)
  // 버그 재현: 우리가 부른 컴팩트가 도는 동안 엔진이 같은 컴팩트를 manual 로 한 번 더 보낸다. compacting 이면 우리 훅이 통과시켜야 한다.
  let nested = false
  on('session.compact', async (_: any, e: any) => {
    if (!nested && e.trigger !== 'manual') {
      nested = true
      await ($.session as any).compact({ trigger: 'manual', instructions: '엔진의 manual', messages: [] })
    }
    seen.compacts.push(e)
    return COMPACTED
  })
  await $.session.start({ ...START } as any)
  const first = await ($.session as any).compact({ trigger: 'manual', instructions: '인계 후 요약', messages: [] })
  expect(first.skip).toMatch(/HANDOFF\.compact\.md/) // 건너뛰고
  await wait()
  expect(seen.ran).toEqual(['compact']) // 인계를 줄 세운다
  expect(seen.compacts).toEqual([])
  await $.prompt.submit(HANDOFF_PROMPT as any)
  await turnOf($)('인계를 썼다.') // 인계 턴이 끝났다: 컴팩트를 부른다
  await wait()
  expect(seen.compacts.length).toBe(2) // 안쪽 manual 도 통과했다
  const mine = seen.compacts.find((c: any) => c.instructions?.includes('HANDOFF.compact.md'))
  expect(mine.instructions).toContain('인계 후 요약') // 사용자 글을 넘긴다
  expect(seen.ran).toEqual(['compact']) // 다시 줄 세우지 않는다
  // 끝난 뒤에는 idle: 다음 /compact 는 다시 인계부터 시작한다
  const second = await ($.session as any).compact({ trigger: 'manual', messages: [] })
  expect(second.skip).toBeDefined()
  await wait()
  expect(seen.ran).toEqual(['compact', 'compact'])
})

test('컴팩트 자동: auto 는 상태와 관계없이 통과하고 인계를 줄 세우지 않는다', async ($, on) => {
  const seen = fakeHost(on, 95)
  on('session.compact', (_: any, e: any) => {
    seen.compacts.push(e)
    return COMPACTED
  })
  await $.session.start({ ...START } as any)
  await turnOf($)('일했다.') // 컨텍스트 95%여도 스스로 인계하지 않는다
  await ($.session as any).compact({ trigger: 'auto', messages: [] })
  await wait()
  expect(seen.compacts.length).toBe(1)
  expect(seen.ran).toEqual([])
})

test('컴팩트 재시도: 첫 거절 뒤 다시 부르고, 마지막 시도까지 실패하면 idle 로 돌아가 알린다', async ($, on) => {
  const seen = fakeHost(on)
  let calls = 0
  let failAlways = false
  on('session.compact', (_: any, e: any) => {
    if (e.trigger === 'manual') return { skip: 'x' } as any // 이 시험은 manual 훅 경로를 쓰지 않는다
    calls += 1
    if (failAlways || calls === 1) throw new Error('a turn is running') // 턴 끝 직후: 엔진이 거절한다
    seen.compacts.push(e)
    return COMPACTED
  })
  await $.session.start({ ...START } as any)
  // 인계를 줄 세우는 가장 짧은 길: 사용자 /compact (훅이 건너뜀) → 인계 턴 → 턴 끝
  const queue = async () => {
    await ($.session as any).compact({ trigger: 'manual', messages: [] })
    await wait()
    await $.prompt.submit(HANDOFF_PROMPT as any)
    await turnOf($)('인계를 썼다.')
    await wait()
  }
  await queue()
  expect(calls).toBe(2) // 첫 거절 + 재시도 성공
  expect(seen.compacts.length).toBe(1)
  failAlways = true
  seen.ran.length = 0
  await queue()
  expect(seen.toasts.at(-1)).toMatch(/^컴팩트하지 못했다/) // 마지막 재시도 실패: 알린다
  failAlways = false
  await ($.session as any).compact({ trigger: 'manual', messages: [] })
  await wait()
  expect(seen.ran).toEqual(['compact', 'compact']) // idle 로 돌아가 다음 /compact 가 다시 인계를 시작한다
})

test('시간 제한: 인계를 알아보지 못한 queued 는 2분 뒤 idle 로 돌아간다. 다른 플러그인의 프롬프트는 인계가 아니다', async ($, on) => {
  let now = 1_000_000
  const seen = fakeHost(on, 10, () => now)
  on('session.compact', (_: any, e: any) => {
    seen.compacts.push(e)
    return COMPACTED
  })
  await $.session.start({ ...START } as any)
  const manual = () => ($.session as any).compact({ trigger: 'manual', messages: [] })
  expect((await manual()).skip).toBeDefined()
  await wait()
  await $.prompt.submit({ text: '펼친 글', origin: { kind: 'plugin', name: 'other' } } as any)
  await turnOf($)('다른 일.') // 인계로 보지 않으므로 컴팩트하지 않는다
  await wait()
  expect(seen.compacts).toEqual([])
  now += 60_000
  expect((await manual()).skip).toBeUndefined() // 아직 queued: 통과한다
  now += 61_000
  expect((await manual()).skip).toBeDefined() // 만료: 다시 인계부터
  await wait()
  expect(seen.ran).toEqual(['compact', 'compact'])
})

test('인계 단추: 컨텍스트가 50% 를 넘으면 보이고, 누르면 /handoff 를 부른다. 컨텍스트가 80% 여도 스스로 인계하지 않는다', async ($, on) => {
  const seen = fakeHost(on, 85)
  on('ui.render', { component: 'AbovePrompt' }, ($: any, e: any) => $.ui.resolve(e).Text({ children: '아래 띠' }))
  await $.session.start({ ...START, surface: 'terminal' } as any)
  await turnOf($)('일했다.')
  await wait()
  expect(seen.ran).toEqual([]) // 자동 인계 없음
  const ui = await $.ui.mount({ plugin: 'wisp-band', component: 'AbovePrompt', props: { hasSurvey: false, isCollapsed: false, isWorking: false, bodyColumns: 120, maxRows: 10 }, surface: 'terminal' } as any)
  expect((await ui.find({ type: 'Text', text: /컨텍스트/ }))?.text).toBeDefined()
  expect((await ui.find({ type: 'Text', text: /아래 띠/ }))?.text).toBe('아래 띠')
  await ui.press({ key: 'f1handoff' })
  await wait()
  expect(seen.ran).toEqual(['']) // 인수 없는 /handoff
  expect(seen.toasts[0]).toMatch(/^인계를 보냈다/)
  expect(await ui.find({ type: 'Button', text: /인계/ } as any)).toBeFalsy() // 누르면 숨긴다
  await ui.unmount()
})
