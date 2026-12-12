// clew-sh MCP 도구의 인자에서 셸에 넘어가는 문자열을 꺼낸다. Bash 훅만 있으면 이 길이 비어 있다.
// 입출력이 없는 순수 함수다. 복사본: packs/claude-plugins/clew-band/hooks/clew-sh.ts.

/** run 은 cmd, run_batch 는 cmds 와 jobs[].cmd, session 은 cmd(start) 와 input(write). */
export function clewShCommands(input: unknown): string[] {
  const args = (typeof input === 'object' && input !== null ? input : {}) as Record<string, unknown>
  const jobs = Array.isArray(args.jobs) ? args.jobs.map(job => (job as { cmd?: unknown } | null)?.cmd) : []
  const cmds = Array.isArray(args.cmds) ? args.cmds : []
  return [args.cmd, args.input, ...cmds, ...jobs].filter((value): value is string => typeof value === 'string' && value !== '')
}
