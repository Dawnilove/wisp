---
name: evolve
description: clew 규칙 진화 제안을 만든다. 사용자가 /evolve를 직접 입력했을 때만 쓴다. 다른 때는 쓰지 않는다.
disable-model-invocation: true
---
<!-- clew-skill -->
1. 셸에서 `clew evolve --prepare --agent claude`를 실행한다. `clew`를 찾지 못하면 `%USERPROFILE%\.clew\bin\clew.cmd`로 실행한다.
2. 출력된 지시를 그대로 따른다. 명령이 실패하면 출력과 "`clew doctor`를 실행한다"를 사용자에게 보이고 끝낸다.
