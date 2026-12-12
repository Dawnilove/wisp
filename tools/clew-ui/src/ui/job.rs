//! 변경 1건의 백그라운드 실행 (토글 또는 CLI 진화 명령).

use crate::toggler::Result;
use crate::ui_state::PendingToggle;
use std::sync::mpsc::{channel, Receiver, TryRecvError};

pub(super) enum JobOutcome {
    Toggle(Box<PendingToggle>, Result),
    Cli {
        label: String,
        result: Result<String>,
    },
}

pub(super) struct Job {
    receiver: Receiver<JobOutcome>,
}

impl Job {
    pub fn spawn(
        pending: PendingToggle,
        work: impl FnOnce(&PendingToggle) -> Result + Send + 'static,
    ) -> Self {
        let (sender, receiver) = channel();
        std::thread::spawn(move || {
            let result = work(&pending);
            // 받는 쪽은 창이 닫힐 때만 사라지므로 보내기 실패는 무시한다.
            let _ = sender.send(JobOutcome::Toggle(Box::new(pending), result));
        });
        Self { receiver }
    }

    pub fn spawn_cli(
        label: impl Into<String>,
        work: impl FnOnce() -> Result<String> + Send + 'static,
    ) -> Self {
        let (sender, receiver) = channel();
        let label = label.into();
        std::thread::spawn(move || {
            let result = work();
            let _ = sender.send(JobOutcome::Cli { label, result });
        });
        Self { receiver }
    }

    /// 아직 실행 중이면 `None`. 기다리지 않는다.
    pub fn poll(&self) -> Option<JobOutcome> {
        match self.receiver.try_recv() {
            Ok(outcome) => Some(outcome),
            Err(TryRecvError::Empty) => None,
            // 스레드가 패닉해도 화면이 "적용 중"에 갇히지 않는다.
            Err(TryRecvError::Disconnected) => Some(JobOutcome::Cli {
                label: "작업".into(),
                result: Err("작업 스레드가 중단됐다".into()),
            }),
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

    fn wait(job: &Job) -> JobOutcome {
        loop {
            if let Some(outcome) = job.poll() {
                return outcome;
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
        assert!(matches!(wait(&job), JobOutcome::Toggle(_, Ok(()))));
    }

    #[test]
    fn a_panicking_worker_becomes_an_error() {
        let job = Job::spawn(pending(), |_| panic!("시험용 패닉"));
        assert!(matches!(wait(&job), JobOutcome::Cli { result: Err(_), .. }));
    }
}
