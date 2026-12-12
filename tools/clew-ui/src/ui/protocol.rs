//! 바이너리에 내장한 화면 파일과 `clew://` 응답. 네트워크는 쓰지 않는다.

use std::borrow::Cow;
use wry::http::{header, Response, StatusCode};

const HTML: &str = "text/html; charset=utf-8";
const CSS: &str = "text/css; charset=utf-8";
const JS: &str = "text/javascript; charset=utf-8";

/// 화면이 스스로도 외부 요청을 하지 못하게 한다.
const CSP: &str = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'";

pub fn asset(path: &str) -> Option<(&'static str, &'static [u8])> {
    Some(match path {
        "/index.html" => (HTML, include_bytes!("assets/index.html")),
        "/styles.css" => (CSS, include_bytes!("assets/styles.css")),
        "/descriptions.js" => (JS, include_bytes!("assets/descriptions.js")),
        "/shaders.js" => (JS, include_bytes!("assets/shaders.js")),
        "/graph.js" => (JS, include_bytes!("assets/graph.js")),
        "/panel.js" => (JS, include_bytes!("assets/panel.js")),
        "/app.js" => (JS, include_bytes!("assets/app.js")),
        "/mascot.jpg" => (
            "image/jpeg",
            include_bytes!("../../../../assets/clew-mascot.jpg"),
        ),
        _ => return None,
    })
}

/// WebView2는 `clew://localhost/`를 `http://clew.localhost/`로 바꿔 부른다.
pub fn is_app_url(url: &str) -> bool {
    url.starts_with("clew://") || url.starts_with("http://clew.localhost/") || url == "about:blank"
}

pub(super) fn respond(path: &str) -> Response<Cow<'static, [u8]>> {
    let (status, mime, body) = match asset(path) {
        Some((mime, body)) => (StatusCode::OK, mime, body),
        None => (StatusCode::NOT_FOUND, HTML, &[][..]),
    };
    let mut response = Response::new(Cow::Borrowed(body));
    *response.status_mut() = status;
    let headers = response.headers_mut();
    headers.insert(header::CONTENT_TYPE, header::HeaderValue::from_static(mime));
    headers.insert(
        header::CONTENT_SECURITY_POLICY,
        header::HeaderValue::from_static(CSP),
    );
    response
}
