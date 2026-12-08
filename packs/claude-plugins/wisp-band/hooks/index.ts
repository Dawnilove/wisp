// wisp-band 진입점. 플러그인 1개는 모듈 1개만 등록할 수 있어 여기서 가드 2개와 띠를 모두 건다.
import type { Register } from 'claude-code'
import { register as registerBand } from './band'
import { register as registerGuard } from './guard'
import { register as registerSecrets } from './secrets'

export const register: Register = (on, options) => {
  registerGuard(on, options)
  registerSecrets(on, options)
  registerBand(on, options)
}
