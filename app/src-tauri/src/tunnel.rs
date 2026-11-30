//! Remote backend: an SSH tunnel to the backend host, restarted with backoff
//! (clodia-platform#755). Nothing changes on the backend host.

use std::time::{Duration, Instant};

/// A free TCP port on 127.0.0.1, found by binding port 0.
pub fn free_port() -> std::io::Result<u16> {
    let l = std::net::TcpListener::bind(("127.0.0.1", 0))?;
    Ok(l.local_addr()?.port())
}

/// The `ssh` arguments for the two forwards.
pub fn ssh_args(host: &str, local_orch: u16, orch_port: u16, local_gw: u16, gw_port: u16) -> Vec<String> {
    vec![
        "-N".into(),
        "-o".into(),
        "BatchMode=yes".into(),
        "-o".into(),
        "ExitOnForwardFailure=yes".into(),
        "-o".into(),
        "ServerAliveInterval=15".into(),
        "-o".into(),
        "ServerAliveCountMax=3".into(),
        "-L".into(),
        format!("127.0.0.1:{local_orch}:127.0.0.1:{orch_port}"),
        "-L".into(),
        format!("127.0.0.1:{local_gw}:127.0.0.1:{gw_port}"),
        host.into(),
    ]
}

/// Backoff after an exit: 1 s doubling to 30 s; back to 1 s after a run that
/// lasted at least a minute (the tunnel was healthy, this is a new failure).
pub fn next_backoff(current: Duration, ran_for: Duration) -> Duration {
    if ran_for >= Duration::from_secs(60) {
        return Duration::from_secs(1);
    }
    (current * 2).min(Duration::from_secs(30))
}

/// Keep `ssh` running for the life of the app. `log` receives one line per
/// start and exit (no arguments beyond the host: they hold no secret, but the
/// log stays short).
pub async fn supervise(host: String, args: Vec<String>, log: impl Fn(String) + Send + 'static) {
    let mut backoff = Duration::from_secs(1);
    loop {
        let started = Instant::now();
        log(format!("tunnel start host={host}"));
        let status = tokio::process::Command::new("ssh")
            .args(&args)
            .kill_on_drop(true)
            .stdin(std::process::Stdio::null())
            .status()
            .await;
        let ran = started.elapsed();
        match status {
            Ok(s) => log(format!("tunnel exit host={host} status={s} after={}s", ran.as_secs())),
            Err(e) => log(format!("tunnel spawn failed host={host}: {e}")),
        }
        backoff = if backoff == Duration::ZERO { Duration::from_secs(1) } else { next_backoff(backoff, ran) };
        tokio::time::sleep(backoff).await;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn args_forward_both_ports_on_loopback_only() {
        let a = ssh_args("terra", 50001, 7842, 50002, 7849);
        assert!(a.contains(&"BatchMode=yes".to_string()));
        assert!(a.contains(&"127.0.0.1:50001:127.0.0.1:7842".to_string()));
        assert!(a.contains(&"127.0.0.1:50002:127.0.0.1:7849".to_string()));
        assert_eq!(a.last().unwrap(), "terra");
    }

    #[test]
    fn backoff_doubles_to_thirty_and_resets_after_a_healthy_run() {
        let s = Duration::from_secs;
        assert_eq!(next_backoff(s(1), s(0)), s(2));
        assert_eq!(next_backoff(s(16), s(5)), s(30));
        assert_eq!(next_backoff(s(30), s(5)), s(30));
        assert_eq!(next_backoff(s(30), s(120)), s(1));
    }

    #[test]
    fn free_port_is_bindable() {
        let p = free_port().unwrap();
        assert!(std::net::TcpListener::bind(("127.0.0.1", p)).is_ok());
    }
}
