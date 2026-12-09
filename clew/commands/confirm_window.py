"""사람 확인 창 (tkinter). UI만 한다. 계산 · 파일 · 네트워크는 하지 않는다."""

import os
import sys

_BODY_LIMIT = 32 * 1024
# 에이전트 도구의 기본 시간 제한(120초) 안에 끝나야 창이 설명 없이 사라지지 않는다.
DEFAULT_TIMEOUT_S = 90
_APPROVE_DELAY_MS = 1000  # 뜨자마자 누른 클릭이 승인이 되지 않게 한다.


def _is_headless() -> bool:
    """GUI 디스플레이가 없는 POSIX 헤드리스 환경인가."""
    if os.name == "nt":
        return False
    if sys.platform == "darwin":
        return bool(os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY")) and not os.environ.get("DISPLAY")
    return not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def ask_in_window(title: str, body: str, timeout_s: int = DEFAULT_TIMEOUT_S) -> bool | None:
    """True = 승인, False = 취소 · 창 닫기 · Esc · 시간 초과, None = 창을 못 열었다."""
    # 시험 · 무인 환경에서 창을 막는 변수다. 막는 쪽(None = 거부)이라 에이전트가 설정해도 승인하지 못한다.
    if os.environ.get("CLEW_NO_WINDOW") == "1" or _is_headless():
        return None
    try:
        import tkinter  # 훅 · 다른 명령의 기동 시간을 늘리지 않게 여기서만 import한다.
    except ImportError:
        return None
    try:
        root = tkinter.Tk()
    except (tkinter.TclError, RuntimeError):  # 데스크톱이 없다.
        return None
    approved = False

    def approve() -> None:
        nonlocal approved
        approved = True
        root.destroy()

    try:
        root.title(title)
        root.geometry("720x480")
        root.attributes("-topmost", True)
        text = body if len(body) <= _BODY_LIMIT else body[:_BODY_LIMIT] + "\n… (표시 한도를 넘어 이하 생략)"
        frame = tkinter.Frame(root)
        buttons = tkinter.Frame(root)
        buttons.pack(side="bottom", fill="x", padx=8, pady=8)
        frame.pack(side="top", fill="both", expand=True, padx=8, pady=8)
        view = tkinter.Text(frame, wrap="word", takefocus=0)
        bar = tkinter.Scrollbar(frame, command=view.yview)
        view.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        view.pack(side="left", fill="both", expand=True)
        view.insert("1.0", text)
        view.configure(state="disabled")
        # 취소를 먼저 만든다. 기본 초점이 취소이고, Tab으로 승인에 간다.
        cancel = tkinter.Button(buttons, text="취소", width=10, command=root.destroy)
        cancel.pack(side="right", padx=4)
        approve_button = tkinter.Button(buttons, text="승인", width=10, command=approve, state="disabled")
        approve_button.pack(side="right", padx=4)
        root.after(_APPROVE_DELAY_MS, lambda: approve_button.configure(state="normal"))
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        root.bind("<Escape>", lambda _event: root.destroy())
        root.bind("<Return>", lambda _event: root.destroy())  # Enter = 취소. 습관적 승인을 줄인다.
        root.after(int(timeout_s * 1000), root.destroy)
        root.focus_force()
        cancel.focus_set()
        root.mainloop()
    except tkinter.TclError:
        return None
    finally:
        try:
            root.destroy()
        except tkinter.TclError:  # 이미 닫혔다.
            pass
    return approved
