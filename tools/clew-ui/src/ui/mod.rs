//! `tao` 창 + 시스템 WebView2. IPC 규칙은 `bridge`, 메시지 모양은 `message`,내장 파일은 `protocol`.

mod bridge;
mod job;
mod message;
mod protocol;

pub use bridge::App;
pub use message::Response;
pub use protocol::{asset, is_app_url};

use base64::{engine::general_purpose::STANDARD, Engine};
use std::path::PathBuf;
use std::time::{Duration, Instant};
use tao::dpi::LogicalSize;
use tao::event::{Event, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoopBuilder};
use tao::window::WindowBuilder;
use wry::{WebContext, WebViewBuilder};

// WebView2 정적 로더가 레지스트리 · ETW 함수를 쓰는데, 의존 크레이트는 이 라이브러리를 링크하지 않는다.
#[cfg(windows)]
#[link(name = "advapi32")]
extern "system" {}

const TITLE: &str = "clew (실타래) · 하네스 제어판";
/// 적용 중인 변경의 완료를 확인하는 간격.
const POLL: Duration = Duration::from_millis(80);

/// 창을 열고 프로세스가 끝날 때까지 돌아오지 않는다. 열지 못했을 때만 `Err`.
pub fn run(home: PathBuf, local_app_data: Option<PathBuf>, on_open: fn()) -> Result<(), String> {
    let event_loop = EventLoopBuilder::<String>::with_user_event().build();
    let window = WindowBuilder::new()
        .with_title(TITLE)
        .with_inner_size(LogicalSize::new(1240.0, 800.0))
        .with_min_inner_size(LogicalSize::new(900.0, 600.0))
        .build(&event_loop)
        .map_err(|e| e.to_string())?;
    // 지정하지 않으면 WebView2가 exe 옆에 데이터 폴더를 만든다.
    let mut context = WebContext::new(local_app_data.as_ref().map(|dir| dir.join("clew-ui")));
    let proxy = event_loop.create_proxy();
    let webview = WebViewBuilder::with_web_context(&mut context)
        .with_custom_protocol("clew".into(), |_, request| {
            protocol::respond(request.uri().path())
        })
        .with_navigation_handler(|url| is_app_url(&url))
        .with_new_window_req_handler(|_| false)
        .with_ipc_handler(move |request| {
            // 보내기 실패는 창이 닫히는 중일 때뿐이다.
            let _ = proxy.send_event(request.into_body());
        })
        .with_url("clew://localhost/index.html")
        .build(&window)
        .map_err(|e| format!("WebView2: {e}"))?;
    on_open();

    let mut app = App::new(home, local_app_data);
    event_loop.run(move |event, _, flow| {
        // 창 · 컨텍스트는 웹뷰보다 오래 살아야 한다.
        let _keep = (&window, &context);
        let response = match event {
            Event::UserEvent(message) => Some(app.handle(&message)),
            Event::WindowEvent {
                event: WindowEvent::CloseRequested,
                ..
            } if !app.busy() => {
                *flow = ControlFlow::Exit;
                return;
            }
            // 적용 중의 닫기는 무시한다. 프로세스가 끝나면 변경이 중간에 끊긴다.
            _ => app.poll(),
        };
        if let Some(response) = response {
            // 실패하면 보낼 화면이 없다.
            let _ = webview.evaluate_script(&script(&response));
        }
        *flow = if app.busy() {
            ControlFlow::WaitUntil(Instant::now() + POLL)
        } else {
            ControlFlow::Wait
        };
    })
}

fn script(response: &Response) -> String {
    // 문자열 키만 가진 값이라 직렬화는 실패하지 않는다.
    let json = serde_json::to_vec(response).unwrap_or_default();
    format!("window.clewReceive(\"{}\")", STANDARD.encode(json))
}
