//! The supervisor's decisions, kept free of processes so they can be tested
//! (clodia-platform#749).

use std::collections::VecDeque;
use std::time::{Duration, Instant, SystemTime};

/// Exit codes with a meaning of their own.
pub const EXIT_ADDR_IN_USE: i32 = 98; // EADDRINUSE: the port was taken between pick and bind
pub const EXIT_FATAL_CONFIG: i32 = 78; // EX_CONFIG: do not restart, show the error (#767)
pub const EXIT_RESTORE_SWAP: i32 = 75; // gateway only: a restore swap is requested (#761)

/// Crashes within `CRASH_WINDOW` that leave a child down.
pub const CRASH_LIMIT: usize = 5;
pub const CRASH_WINDOW: Duration = Duration::from_secs(5 * 60);
/// A port collision counts only when the child dies this fast.
pub const PORT_RETRY_WINDOW: Duration = Duration::from_secs(5);
pub const PORT_RETRIES: u32 = 3;
pub const BACKOFF_CAP: Duration = Duration::from_secs(60);
/// A run this long was healthy: the next crash starts the backoff again.
pub const HEALTHY_RUN: Duration = Duration::from_secs(5 * 60);

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Decision {
    /// Start it again after this delay, on the same port.
    Restart(Duration),
    /// Start it again at once on a new port.
    NewPort,
    /// Leave it down and show this.
    GiveUp(String),
    /// Stop every child, perform the restore swap, start them again.
    RestoreSwap,
}

#[derive(Debug, Default)]
pub struct Policy {
    crashes: VecDeque<Instant>,
    backoff: Option<Duration>,
    port_retries: u32,
}

impl Policy {
    /// What to do after a child exited with `code` (None = killed by a
    /// signal) after running `ran_for`.
    pub fn on_exit(&mut self, name: &str, code: Option<i32>, ran_for: Duration, now: Instant) -> Decision {
        match code {
            Some(EXIT_FATAL_CONFIG) => {
                return Decision::GiveUp(format!("{name} refused to start (exit 78: fatal configuration)"))
            }
            Some(EXIT_RESTORE_SWAP) if name == "gateway" => return Decision::RestoreSwap,
            Some(EXIT_ADDR_IN_USE) if ran_for < PORT_RETRY_WINDOW => {
                if self.port_retries < PORT_RETRIES {
                    self.port_retries += 1;
                    return Decision::NewPort;
                }
                return Decision::GiveUp(format!("{name} found no free port after {PORT_RETRIES} attempts"));
            }
            _ => {}
        }
        if ran_for >= HEALTHY_RUN {
            self.backoff = None;
            self.port_retries = 0;
        }
        self.crashes.push_back(now);
        while let Some(first) = self.crashes.front() {
            if now.duration_since(*first) > CRASH_WINDOW {
                self.crashes.pop_front();
            } else {
                break;
            }
        }
        if self.crashes.len() >= CRASH_LIMIT {
            return Decision::GiveUp(format!(
                "{name} crashed {CRASH_LIMIT} times in {} minutes",
                CRASH_WINDOW.as_secs() / 60
            ));
        }
        let next = match self.backoff {
            None => Duration::from_secs(1),
            Some(d) => (d * 2).min(BACKOFF_CAP),
        };
        self.backoff = Some(next);
        Decision::Restart(next)
    }

    /// A deliberate restart (update, settings, swap) is not a crash.
    pub fn reset(&mut self) {
        *self = Self::default();
    }
}

/// Detects that the machine slept: the wall clock moved, the monotonic one
/// did not (clodia-platform#749, like the scheduler's #711).
#[derive(Debug)]
pub struct WakeGap {
    last: Option<(SystemTime, Instant)>,
    pub threshold: Duration,
}

impl Default for WakeGap {
    fn default() -> Self {
        Self { last: None, threshold: Duration::from_secs(30) }
    }
}

impl WakeGap {
    /// Sample the clocks; the time asleep when it exceeds the threshold.
    pub fn tick(&mut self, wall: SystemTime, mono: Instant) -> Option<Duration> {
        let last = self.last.replace((wall, mono));
        let (w0, m0) = last?;
        let wall_moved = wall.duration_since(w0).unwrap_or_default();
        let mono_moved = mono.saturating_duration_since(m0);
        let gap = wall_moved.saturating_sub(mono_moved);
        (gap > self.threshold).then_some(gap)
    }
}
