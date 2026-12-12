//! 변경 1건의 백그라운드 실행.

use crate::toggler::Result;
use crate::ui_state::PendingToggle;
use std::sync::mpsc::{channel, Receiver, TryRecvError};

pub(super) struct Job {
    pub pending: PendingToggle,
    receiver: Receiver<Result>,
}

impl Job {
    pub fn spawn(
        pending: PendingToggle,
        work: impl FnOnce(&PendingToggle) -> Result + Send + 'static,
    ) -> Self {
        let (sender, receiver) = channel();
        let input = pending.clone();
        std::thread::spawn(move || {
            // 받는 쪽은 창이 닫힐 때만 사라지므로 보내기 실패는 무시한다.
            let _ = sender.send(work(&input));
        });
        Self { pending, receiver }
    }

    /// 아직 실행 중이면 `None`. 기다리지 않는다.
    pub fn poll(&self) -> Option<Result> {
        match self.receiver.try_recv() {
            Ok(result) => Some(result),
            Err(TryRecvError::Empty) => None,
            // 스레드가 패닉해도 화면이 "적용 중"에 갇히지 않는다.
            Err(TryRecvError::Disconnected) => Some(Err("작업 스레드가 중단됐다".into())),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::*;

    fn pending() -> PendingToggle {
        PendingToggle {
            item: HarnessItem {
                id: "x".into(),
                name: "x".into(),
                agent: Agent::Shared,
                origin: Origin::UserAdded,
                category: Category::Skill,
                enabled: true,
                toggleable: true,
                source_path: "x".into(),
                summary: String::new(),
                detail: String::new(),
                tokens: 0,
                action: ToggleAction::None,
            },
            preview: String::new(),
        }
    }

    fn wait(job: &Job) -> Result {
        loop {
            if let Some(result) = job.poll() {
                return result;
            }
            std::thread::yield_now();
        }
    }

    #[test]
    fn poll_does_not_block_while_work_runs() {
        let (release, blocked) = channel::<()>();
        let job = Job::spawn(pending(), move |_| {
            blocked.recv().map_err(|e| e.to_string())
        });
        assert!(job.poll().is_none());
        release.send(()).unwrap();
        assert_eq!(wait(&job), Ok(()));
    }

    #[test]
    fn a_panicking_worker_becomes_an_error() {
        let job = Job::spawn(pending(), |_| panic!("시험용 패닉"));
        assert!(wait(&job).is_err());
    }
}
