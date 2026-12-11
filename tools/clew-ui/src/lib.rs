//! `clew-ui`: 관측(`scanner`) · 변경(`toggler`) · 화면 상태(`ui_state`) · 그리기(`ui`)를 분리한다.
//! 디스크 접근의 안전 규칙은 `fs_safe` 한 곳에 있다.

pub mod app;
mod fs_safe;
mod mask;
pub mod model;
pub mod scanner;
pub mod toggler;
mod ui;
pub mod ui_state;
