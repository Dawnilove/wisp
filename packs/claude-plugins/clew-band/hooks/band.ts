// band: 입력창 위 글자 띠 한 줄.
//   하위 │ 컨텍스트 % │ 주 % │ 턴 │ 캐시 │ 추이        (오른쪽 끝에 인계 ▸ 단추)
// 창이 좁으면 우선순위가 낮은 칸(번호가 큰 것)부터 숨긴다.
// /compact 를 치면 컴팩트 전에 /handoff compact 로 인계 문서를 먼저 쓴다. 컨텍스트가 차도 스스로 인계하지 않는다 (LLM 턴을 몰래 열지 않는다).
// 호스트가 소스에서 on(...) 과 $.noun.method(...) 를 읽으므로 literal 로 쓰고, $ 를 받는 도우미는 최상위 함수로 둔다.

import type { Register } from 'claude-code'

const HISTORY = 12
const BARS = '▁▂▃▄▅▆▇█'
const CACHE_MINUTES = 60
const TICK_MS = 5000
const GAUGE = 6

type Level = 'info' | 'warn' | 'err' | 'ok' | 'mute'
// bar: 0~100 사용률이면 값 앞에 6칸 게이지를 그린다.
export type Seg = { prio: number; label?: string; bar?: number; value: string; level?: Level }
const LEVEL_COLOR: Record<string, string> = { ok: 'success', info: 'suggestion', warn: 'warning', err: 'error' }

export const gauge = (p: number): [string, string] => {
  const n = Math.max(0, Math.min(GAUGE, Math.round((p / 100) * GAUGE)))
  return ['▰'.repeat(n), '▱'.repeat(GAUGE - n)]
}
const segText = (s: Seg) => [s.label, s.bar === undefined ? '' : gauge(s.bar).join(''), s.value].filter(Boolean).join(' ')
const isAlert = (s: Seg) => s.level === 'warn' || s.level === 'err'
// 색만으로 말하지 않도록 이상 값 앞에 기호를 붙인다.
const mark = (level: Level | undefined, v: string) => (level === 'err' ? `✗ ${v}` : level === 'warn' ? `⚠ ${v}` : v)

export function fmtDur(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000))
  if (s < 60) return `${s}초`
  if (s < 3600) return `${Math.floor(s / 60)}분 ${String(s % 60).padStart(2, '0')}초`
  return `${Math.floor(s / 3600)}시간 ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}분`
}

let turnStartedAt = 0
let lastTurnSec: number | null = null
let lastAnswerAt = 0
let children = 0
let context: { percent: number } | null = null
let weekPercent: number | null = null
let history: number[] = []
let ticker: { cancel: () => void } | null = null

// 컨텍스트가 이만큼 차면 띠에 "인계 ▸" 단추를 둔다. 세션을 짧게 끊고 인계 문서로 넘기기 쉽게 한다.
const HANDOFF_AT = 50
let handoff: 'idle' | 'sent' | 'running' = 'idle' // 인계 단추가 보낸 /handoff 의 진행

// 컴팩트 전 인계: 줄 섬 → 인계 턴 도는 중 → (턴 끝) 컴팩트 호출 중 → 끝.
// compacting: 우리가 부른 컴팩트다. 엔진이 이것을 manual 로 보내도 우리 훅이 다시 가로채면 인계가 반복되므로, 이 상태면 훅이 통과시킨다.
export type CompactFlow = 'idle' | 'queued' | 'running' | 'compacting'
let compactFlow: CompactFlow = 'idle'
const COMPACT_FILE = 'HANDOFF.compact.md' // 사용자가 /handoff 로 쓴 HANDOFF.md 를 덮지 않는다
const COMPACT_NOTE = `컴팩트 직전에 인계 문서 ${COMPACT_FILE} 를 썼다. 요약 맨 앞에 "인계 문서: ${COMPACT_FILE} (이어서 일하기 전에 먼저 읽는다)" 를 쓴다`
let compactAsk: string | undefined // 사용자가 /compact 뒤에 쓴 글. 미룬 컴팩트에 그대로 넘긴다
const COMPACT_RETRY_MS = 1000 // 인계 턴이 끝난 뒤 컴팩트가 거절되면 다시 부르는 간격
const COMPACT_RETRIES = 10
const showHandoff = () => handoff === 'idle' && compactFlow === 'idle' && (context?.percent ?? 0) >= HANDOFF_AT

// 보낸 /handoff 를 알아보지 못하면 sent · queued 에서 못 나온다. 턴이 없는 채로 이만큼 지나면 포기한다.
const FLOW_TIMEOUT_MS = 2 * 60_000
let waitingSince = 0 // sent · queued 가 된 시각 또는 그 뒤 마지막 턴이 끝난 시각

function expireStaleFlow(now: number) {
  // 턴이 도는 동안 /handoff 는 줄을 서 있으므로 세지 않는다.
  if (turnStartedAt > lastAnswerAt || now - waitingSince < FLOW_TIMEOUT_MS) return
  if (handoff === 'sent') handoff = 'idle'
  if (compactFlow === 'queued') {
    compactFlow = 'idle'
    compactAsk = undefined
  }
}

const reason = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** /handoff 명령을 부른다. 스킬 명령은 plugin:handoff 처럼 이름이 붙을 수 있어 목록에서 찾는다. */
function runHandoff($: any, args: string): Promise<unknown> {
  // prompt.submit 은 / 로 시작하는 글을 거절한다: 명령은 command.run 으로 부른다
  return $.command.list().then((commands: { name: string }[]) => {
    const found = commands.find(c => c.name === 'handoff' || c.name.endsWith(':handoff'))
    if (!found) throw new Error('handoff 명령이 없다')
    return $.command.run({ command: found.name, args })
  })
}

/** 컴팩트 전 인계를 줄 세운다. 훅 안에서는 명령을 부를 수 없어 clock.after 로 훅 밖에서 부른다. */
function queueCompactHandoff($: any) {
  compactFlow = 'queued'
  $.ui.invalidate('ui.render')
  $.clock.after(0, () => {
    void $.ui.toast(`컴팩트 전에 ${COMPACT_FILE} 에 인계를 쓴다. 그 턴이 끝나면 컴팩트한다`)
    return runHandoff($, 'compact').catch((error: unknown) => {
      void $.ui.toast(`컴팩트 전 인계를 시작하지 못했다: ${reason(error)}`)
      compactFlow = 'idle'
      compactAsk = undefined
      $.ui.invalidate('ui.render')
    })
  })
}

/** 인계 턴이 끝났다: 사용자의 /compact 글과 인계 문서 안내를 지시로 넘겨 컴팩트한다. */
function compactAfterHandoff($: any) {
  compactFlow = 'compacting'
  const instructions = [compactAsk, COMPACT_NOTE].filter(Boolean).join('\n\n')
  compactAsk = undefined
  // 엔진은 턴이 도는 동안 컴팩트를 거절한다. 턴 끝 훅 직후에는 아직 턴 안일 수 있어 잠시 뒤 다시 부른다.
  const attempt = (left: number): Promise<unknown> =>
    $.session.compact({ instructions }).then(
      () => {
        compactFlow = 'idle'
        $.ui.invalidate('ui.render')
      },
      (error: unknown) => {
        if (left > 0) return $.clock.after(COMPACT_RETRY_MS, () => attempt(left - 1))
        compactFlow = 'idle'
        $.ui.invalidate('ui.render')
        void $.ui.toast(`컴팩트하지 못했다: ${reason(error)}. 인계 문서는 ${COMPACT_FILE} 에 있다`)
      },
    )
  $.clock.after(0, () => attempt(COMPACT_RETRIES))
}

/** 인계 단추: 한 번 누르면 그 /handoff 턴이 끝날 때까지 숨긴다. 작업 중에 누르면 줄을 서서 반응이 늦어 다시 누르기 쉽다. */
function sendHandoff($: any) {
  handoff = 'sent'
  waitingSince = Number.MAX_SAFE_INTEGER // 시각을 읽기 전에는 만료하지 않는다
  void $.clock.now().then((now: number) => (waitingSince = now))
  $.ui.invalidate('ui.render')
  // 누른 것이 보이게 바로 알린다: 턴이 도는 중이면 /handoff 는 그 턴이 끝난 뒤에 시작해 한참 반응이 없다.
  void $.ui.toast('인계를 보냈다. 지금 하던 턴이 끝나면 /handoff 를 시작한다')
  runHandoff($, '').catch((error: unknown) => {
    void $.ui.toast(`인계를 보내지 못했다: ${reason(error)}. 입력창에 /handoff 를 직접 입력한다`)
    handoff = 'idle'
    $.ui.invalidate('ui.render')
  })
}

async function tick($: any) {
  try {
    const list: any[] = await $.agent.list()
    children = list.filter(a => a.status === 'running').length
  } catch {
    // 목록을 못 읽으면 이전 값을 둔다
  }
  expireStaleFlow(await $.clock.now())
  $.ui.invalidate('ui.render')
}

function applyUsage(u: any) {
  const c = u?.context
  if (c?.window) context = { percent: Math.round(c.percent ?? ((c.tokens ?? 0) / c.window) * 100) }
  const limits: any[] = u?.rateLimits ?? []
  const w = limits.find(r => r.kind === 'seven_day') ?? limits.find(r => String(r.kind).startsWith('seven_day'))
  if (w) weekPercent = w.percentUsed
}

const forecast = (p: number): string => (p < 25 ? '☀' : p < 50 ? '☁' : p < 75 ? '☂' : p < 90 ? '☇' : '↯')

export function barsOf(h: number[]): string {
  // 가장 낮은 막대는 ▂ 로 한다: 바닥 막대(▁)는 밑줄처럼 보인다.
  return h.map(p => BARS[Math.max(1, Math.min(BARS.length - 1, Math.floor((p / 100) * BARS.length)))]).join('')
}

function buildSegs(now: number, isWorking: boolean): Seg[] {
  const segs: Seg[] = [{ prio: 2, label: '하위', value: String(children), level: children > 0 ? 'info' : 'mute' }]
  if (context) {
    const p = context.percent
    const level: Level | undefined = p >= 85 ? 'err' : p >= 70 ? 'warn' : undefined
    segs.push({ prio: 3, label: '컨텍스트', bar: p, value: mark(level, `${p}%`), level })
  }
  if (weekPercent !== null) segs.push({ prio: 4, label: '주', bar: weekPercent, value: `${Math.round(weekPercent)}%` })
  if (isWorking && turnStartedAt > 0) segs.push({ prio: 5, label: '턴', value: fmtDur(now - turnStartedAt), level: 'info' })
  else if (lastTurnSec !== null) segs.push({ prio: 5, label: '턴', value: fmtDur(lastTurnSec * 1000), level: 'mute' })
  if (!isWorking && lastAnswerAt > 0) {
    const left = CACHE_MINUTES - Math.floor((now - lastAnswerAt) / 60_000)
    if (left <= 0) segs.push({ prio: 7, label: '캐시', value: mark('err', '만료'), level: 'err' })
    else {
      const level: Level = left <= 10 ? 'err' : left <= 20 ? 'warn' : 'mute'
      segs.push({ prio: 7, label: '캐시', value: mark(level, `${left}분`), level })
    }
  }
  if (context && history.length > 0) segs.push({ prio: 8, value: history.length >= 2 ? `${forecast(context.percent)} ${barsOf(history)}` : forecast(context.percent), level: 'mute' })
  return segs
}

/** 폭에 들어갈 때까지 번호가 가장 큰 칸부터 뺀다. 이상(warn/err) 칸은 마지막까지 남긴다. */
export function fit(segs: Seg[], cols: number): Seg[] {
  // 한글·한자는 터미널에서 두 칸을 차지한다.
  const cells = (t: string) => [...t].reduce((n, ch) => n + (/[ᄀ-ᅟ⺀-꓏가-힣豈-﫿＀-｠]/.test(ch) ? 2 : 1), 0)
  const width = (list: Seg[]) => list.reduce((n, s) => n + cells(segText(s)) + 3, 0) - 3
  let kept = [...segs]
  // 글자 폭이 계산과 달라도 줄이 꺾이지 않도록 여유를 6칸 둔다.
  while (kept.length > 1 && width(kept) > cols - 6) {
    const quiet = kept.filter(s => !isAlert(s))
    const pool = quiet.length > 0 ? quiet : kept
    const worst = Math.max(...pool.map(s => s.prio))
    kept = kept.filter(s => s.prio !== worst)
  }
  return kept.sort((a, b) => a.prio - b.prio)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    ticker?.cancel()
    ticker = $.clock.every(TICK_MS, () => tick($))
    try {
      applyUsage(await $.session.usage())
    } catch {
      // 사용량을 아직 못 읽어도 띠는 나머지 칸으로 뜬다
    }
    $.ui.invalidate('ui.render')
    return result
  })

  // 사용자가 입력했다: 턴 시간을 재기 시작한다. 인계 단추나 /compact 흐름이 보낸 /handoff 가 시작되면 표시한다.
  on('prompt.submit', async ($, e, next) => {
    turnStartedAt = await $.clock.now()
    // 엔진이 명령을 펼쳐 넘겨도 알아보게, 이 플러그인이 보낸 프롬프트도 인정한다 (펼친 글은 /handoff 로 시작하지 않을 수 있다)
    const origin = (e as any).origin
    const isHandoff = (origin?.kind === 'plugin' && origin.name === 'clew-band') || String(e.text ?? '').trim().startsWith('/handoff')
    if (handoff === 'sent' && isHandoff) handoff = 'running'
    if (compactFlow === 'queued' && isHandoff) compactFlow = 'running'
    return next(e)
  })

  // 턴이 끝났다: 턴 시간·캐시를 적는다. 하위 에이전트의 턴은 건너뛴다.
  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    if ((e as any).agentId) return result
    if (handoff === 'running') handoff = 'idle'
    const now = await $.clock.now()
    lastTurnSec = Math.round((now - turnStartedAt) / 1000)
    lastAnswerAt = now
    waitingSince = now
    if (context) history = [...history, context.percent].slice(-HISTORY)
    await tick($)
    if (compactFlow === 'running') compactAfterHandoff($)
    return result
  })

  // 사용자가 /compact 를 쳤다: 지금은 건너뛰고 인계 문서를 먼저 쓴다. 자동 컴팩트(auto)는 막으면 넘칠 수 있어 그대로 둔다.
  // compacting 이면 우리가 부른 컴팩트이므로 trigger 와 관계없이 통과시킨다 (idle 이 아니면 아래에서 통과한다).
  on('session.compact', async ($, e, next) => {
    if (e.agentId !== undefined || e.trigger !== 'manual') return next(e)
    const now = await $.clock.now()
    expireStaleFlow(now)
    if (compactFlow !== 'idle') return next(e)
    waitingSince = now
    compactAsk = e.instructions
    queueCompactHandoff($)
    return { skip: `먼저 ${COMPACT_FILE} 에 인계를 쓴다` }
  })

  on('session.measure', async ($, e, next) => {
    applyUsage(e)
    $.ui.invalidate('ui.render')
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const props: any = (e as any).props ?? {}
    if (props.hasSurvey) return next(e)
    const segs = buildSegs(Date.now(), props.isWorking === true)
    // 입력창 위 띠는 한 자리라서, 아래 플러그인의 띠를 먼저 받아 위에 함께 그린다.
    const beneath: any = await next(e)
    const cols: number = props.bodyColumns ?? 80
    const { Box, Text, Button } = $.ui.resolve(e) as any
    // 오른쪽 끝 단추 자리(약 12칸)를 빼고 칸을 고른다.
    const cells: any[] = fit(segs, cols - 12).map((s, i) => {
      const tone = LEVEL_COLOR[s.level ?? '']
      // 이상 값은 색 알약으로, 사용률은 색 게이지로 그린다. 칸 안에서는 줄을 바꾸지 않고 끝을 줄인다.
      const pill = isAlert(s) || (!s.label && (s.level === 'ok' || s.level === 'info'))
      const value = pill
        ? Text({ key: 'v', color: 'inverseText', backgroundColor: tone, bold: true, children: ` ${s.value} ` })
        : Text({ key: 'v', color: tone, dimColor: s.level === 'mute', weight: s.bar !== undefined ? 'bold' : undefined, children: s.value })
      const parts: any[] = []
      if (s.label) parts.push(Text({ key: 'l', dimColor: true, children: `${s.label} ` }))
      if (s.bar !== undefined) {
        const [filled, empty] = gauge(s.bar)
        parts.push(Text({ key: 'g', color: tone ?? 'suggestion', children: filled }), Text({ key: 'gb', dimColor: true, children: `${empty} ` }))
      }
      parts.push(value)
      return Text({ key: `f1s${i}`, wrap: 'truncate-end', children: parts })
    })
    const row = Box({
      key: 'f1',
      children: [
        Box({ key: 'f1cells', gap: 3, flexShrink: 1, children: cells }),
        Box({ key: 'f1fill', flexGrow: 1 }),
        showHandoff() ? Button({ key: 'f1handoff', label: '인계 ▸', plain: true, dimColor: true, onPress: () => sendHandoff($) }) : null,
      ],
    })
    const mine = Box({ key: 'clew-band', flexDirection: 'column', children: [row] })
    return beneath ? Box({ flexDirection: 'column', children: [Box({ key: 'beneath', flexDirection: 'column', children: [beneath] }), mine] }) : mine
  })
}
