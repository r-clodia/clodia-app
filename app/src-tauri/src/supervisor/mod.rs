//! Native backends (clodia-platform#749, ADR 0001 §3–§5).
//!
//! With `mode = "native"` in app.toml the app starts the gateway and the
//! orchestrator as its own children on free loopback ports, watches them,
//! restarts them, and stops them when it quits. Each child gets its own
//! process group, so stopping the orchestrator also stops the CLIs it spawned.
//! Start order: the gateway, wait for `GET /health` 200, then the orchestrator.

pub mod policy;
#[cfg(test)]
mod tests;

use crate::logging::RotatingLog;
use policy::{Decision, Policy, WakeGap};
use std::collections::VecDeque;
use std::path::{Path, PathBuf};
use std::process::{ExitStatus, Stdio};
use std::sync::{Arc, Mutex, RwLock};
use std::time::{Duration, Instant, SystemTime};
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::process::{Child, Command};
use tokio::sync::{mpsc, oneshot};

/// A backend URL the front door reads on every request: it changes when a
/// child moves to a new port.
pub type Upstream = Arc<RwLock<String>>;

pub fn upstream(url: impl Into<String>) -> Upstream {
    Arc::new(RwLock::new(url.into()))
}

pub fn read(u: &Upstream) -> String {
    match u.read() {
        Ok(g) => g.clone(),
        Err(p) => p.into_inner().clone(),
    }
}

/// The header that authenticates the app to the orchestrator's `/app/*`.
pub const APP_SECRET_HEADER: &str = "X-Clodia-App-Secret";
/// Lines of a child's log kept for the error page.
pub const TAIL_LINES: usize = 50;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Which {
    Gateway,
    Orchestrator,
}

impl Which {
    pub fn name(self) -> &'static str {
        match self {
            Which::Gateway => "gateway",
            Which::Orchestrator => "orchestrator",
        }
    }
}

/// How to start one child.
#[derive(Debug, Clone)]
pub struct ChildSpec {
    pub program: PathBuf,
    pub args: Vec<String>,
    pub cwd: PathBuf,
    pub env: Vec<(String, String)>,
}

/// The ports and secrets of this launch.
#[derive(Debug, Clone)]
pub struct Launch {
    pub gateway_port: u16,
    pub orchestrator_port: u16,
    pub app_secret: String,
    pub orchestrator_secret: String,
}

/// Timeouts, shorter in tests.
#[derive(Debug, Clone)]
pub struct Timing {
    pub ready: Duration,
    pub stop_grace: Duration,
    pub inflight_max: Duration,
    pub poll: Duration,
}

impl Default for Timing {
    fn default() -> Self {
        Self {
            ready: Duration::from_secs(30),
            stop_grace: Duration::from_secs(10),
            inflight_max: Duration::from_secs(10 * 60),
            poll: Duration::from_millis(250),
        }
    }
}

pub type SpecFn = dyn Fn(Which, &Launch) -> ChildSpec + Send + Sync;
pub type Notify = dyn Fn(String) + Send + Sync;

/// What the supervisor can be asked.
pub enum Cmd {
    /// Wait for the turns in flight, then restart both (update, settings).
    RestartGuarded,
    /// The machine woke up: tell the orchestrator.
    Wake,
    /// Stop both children; the sender is answered when they are gone.
    Stop(oneshot::Sender<()>),
}

/// The handle the rest of the app keeps.
#[derive(Clone)]
pub struct Handle {
    pub gateway: Upstream,
    pub orchestrator: Upstream,
    tx: mpsc::UnboundedSender<Cmd>,
}

impl Handle {
    pub fn send(&self, cmd: Cmd) {
        let _ = self.tx.send(cmd);
    }

    /// Stop both children, waiting at most `max`.
    pub async fn stop(&self, max: Duration) {
        let (tx, rx) = oneshot::channel();
        if self.tx.send(Cmd::Stop(tx)).is_ok() {
            let _ = tokio::time::timeout(max, rx).await;
        }
    }
}

/// `CLODIA_PYTHON`, else the component's development venv.
pub fn python_for(source: &Path, component: &str, configured: Option<&Path>) -> PathBuf {
    if let Some(p) = configured {
        return p.to_path_buf();
    }
    if let Ok(p) = std::env::var("CLODIA_PYTHON") {
        if !p.trim().is_empty() {
            return PathBuf::from(p);
        }
    }
    let venv = source.join(component).join(".venv");
    if cfg!(windows) {
        venv.join("Scripts").join("python.exe")
    } else {
        venv.join("bin").join("python")
    }
}

/// PATH for the children: a GUI app on macOS inherits only the system
/// directories, and the backends need node, npx and git.
pub fn child_path(inherited: Option<&str>) -> String {
    let mut parts: Vec<String> = Vec::new();
    for p in ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"] {
        parts.push(p.to_string());
    }
    if let Some(inh) = inherited {
        for p in inh.split(':') {
            if !p.is_empty() && !parts.iter().any(|x| x == p) {
                parts.push(p.to_string());
            }
        }
    }
    parts.join(":")
}

/// The gateway's internal socket (#751): `<data>/run/gw.sock`, or
/// `$TMPDIR/clodia-<uid>/gw.sock` when that path is too long for a unix
/// socket (macOS allows 104 bytes).
pub fn internal_socket(data_dir: &Path) -> PathBuf {
    let preferred = data_dir.join("run").join("gw.sock");
    if preferred.as_os_str().len() <= 100 {
        return preferred;
    }
    #[cfg(unix)]
    let uid = unsafe { libc::getuid() };
    #[cfg(not(unix))]
    let uid = 0;
    std::env::temp_dir().join(format!("clodia-{uid}")).join("gw.sock")
}

/// The environment of a child (ADR 0001 §3, issue #749 "Env passed to children").
pub fn child_env(launch: &Launch, data_dir: &Path, bundle: &Path) -> Vec<(String, String)> {
    vec![
        ("CLODIA_GATEWAY_PORT".into(), launch.gateway_port.to_string()),
        ("CLODIA_ORCH_PORT".into(), launch.orchestrator_port.to_string()),
        ("SERVER_HOST".into(), "127.0.0.1".into()),
        ("CLODIA_TOOLS_MCP_URL".into(), format!("http://127.0.0.1:{}/mcp/", launch.gateway_port)),
        ("CLODIA_APP_SECRET".into(), launch.app_secret.clone()),
        ("CLODIA_ORCHESTRATOR_SECRET".into(), launch.orchestrator_secret.clone()),
        ("CLODIA_ISOLATION_SELFCHECK".into(), "native".into()),
        ("CLODIA_MCP_SANDBOX".into(), "off".into()),
        ("PATH".into(), child_path(std::env::var("PATH").ok().as_deref())),
        // The one data root and the read-only code (#750).
        ("CLODIA_HOME".into(), data_dir.to_string_lossy().into_owned()),
        ("CLODIA_BUNDLE_ROOT".into(), bundle.to_string_lossy().into_owned()),
        // The gateway's /internal routes, on a unix socket only (#751).
        ("CLODIA_GATEWAY_INTERNAL_SOCKET".into(), internal_socket(data_dir).to_string_lossy().into_owned()),
    ]
}

/// The real children: the backends of the source checkout.
pub fn source_specs(source: PathBuf, python: Option<PathBuf>, data_dir: PathBuf) -> Box<SpecFn> {
    Box::new(move |which, launch| {
        let env = child_env(launch, &data_dir, &source);
        match which {
            Which::Gateway => {
                let dir = source.join("gateway");
                ChildSpec {
                    program: python_for(&source, "gateway", python.as_deref()),
                    args: vec![
                        dir.join("cli.py").to_string_lossy().into_owned(),
                        "--http".into(),
                        "--host".into(),
                        "127.0.0.1".into(),
                        "--port".into(),
                        launch.gateway_port.to_string(),
                    ],
                    cwd: dir,
                    env,
                }
            }
            Which::Orchestrator => ChildSpec {
                program: python_for(&source, "orchestrator", python.as_deref()),
                args: vec!["-m".into(), "server.main".into()],
                cwd: source.join("orchestrator"),
                env,
            },
        }
    })
}

/// 32 random bytes, hex.
pub fn new_secret() -> String {
    let mut b = [0u8; 32];
    getrandom::fill(&mut b).expect("the OS random source is unavailable");
    b.iter().map(|x| format!("{x:02x}")).collect()
}

/// `GET`/`POST` on 127.0.0.1:`port`: status and body, or None when nothing
/// answers within 3 s. Plain HTTP/1.0, enough for /health and /app/*.
pub async fn local_http(method: &str, port: u16, path: &str, headers: &[(&str, &str)]) -> Option<(u16, String)> {
    let fut = async {
        let mut s = tokio::net::TcpStream::connect(("127.0.0.1", port)).await.ok()?;
        let mut req = format!("{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nContent-Length: 0\r\n");
        for (k, v) in headers {
            req.push_str(&format!("{k}: {v}\r\n"));
        }
        req.push_str("\r\n");
        s.write_all(req.as_bytes()).await.ok()?;
        let mut buf = Vec::new();
        s.read_to_end(&mut buf).await.ok()?;
        let text = String::from_utf8_lossy(&buf).into_owned();
        let status = text.split_whitespace().nth(1)?.parse().ok()?;
        let body = text.split_once("\r\n\r\n").map(|(_, b)| b.to_string()).unwrap_or_default();
        Some((status, body))
    };
    tokio::time::timeout(Duration::from_secs(3), fut).await.ok().flatten()
}

/// `turns_in_flight` from the orchestrator's answer.
pub fn parse_inflight(body: &str) -> Option<u64> {
    let i = body.find("\"turns_in_flight\"")?;
    let rest = body[i..].split_once(':')?.1.trim_start();
    let digits: String = rest.chars().take_while(|c| c.is_ascii_digit()).collect();
    digits.parse().ok()
}

struct Running {
    child: Child,
    pid: u32,
    started: Instant,
}

struct Slot {
    which: Which,
    port: u16,
    running: Option<Running>,
    policy: Policy,
    restart_at: Option<Instant>,
    down: Option<String>,
    log: Arc<RotatingLog>,
    tail: Arc<Mutex<VecDeque<String>>>,
}

impl Slot {
    fn new(which: Which, port: u16, data_dir: &Path) -> Self {
        Self {
            which,
            port,
            running: None,
            policy: Policy::default(),
            restart_at: None,
            down: None,
            log: Arc::new(RotatingLog::new(
                &data_dir.join("logs").join(format!("{}.log", which.name())),
                10 * 1024 * 1024,
                5,
            )),
            tail: Arc::new(Mutex::new(VecDeque::new())),
        }
    }

    fn tail_text(&self) -> String {
        let t = self.tail.lock().map(|g| g.clone()).unwrap_or_default();
        t.into_iter().collect::<Vec<_>>().join("\n")
    }
}

/// Send `sig` to the process group led by `pid`.
#[cfg(unix)]
fn signal_group(pid: u32, sig: i32) {
    // SAFETY: killpg only sends a signal; a stale group id fails with ESRCH.
    unsafe {
        libc::killpg(pid as libc::pid_t, sig);
    }
}

#[cfg(unix)]
fn group_alive(pid: u32) -> bool {
    // SAFETY: signal 0 checks for existence and sends nothing.
    unsafe { libc::killpg(pid as libc::pid_t, 0) == 0 }
}

async fn wait_running(r: &mut Option<Running>) -> ExitStatus {
    match r {
        Some(run) => match run.child.wait().await {
            Ok(s) => s,
            Err(_) => std::future::pending().await,
        },
        None => std::future::pending().await,
    }
}

async fn sleep_until(at: Option<Instant>) {
    match at {
        Some(t) => tokio::time::sleep_until(tokio::time::Instant::from_std(t)).await,
        None => std::future::pending().await,
    }
}

pub struct Supervisor {
    pub data_dir: PathBuf,
    pub specs: Box<SpecFn>,
    pub timing: Timing,
    /// Called when a child stays down: the message and its last log lines.
    pub on_fatal: Box<Notify>,
    /// Performs the restore swap (#761) between stop and start.
    pub restore_swap: Box<dyn Fn() + Send + Sync>,
    /// Added to every child's environment: the /tools token, the web UI's
    /// origin, the build info (#751).
    pub extra_env: Vec<(String, String)>,
    pub app_log: Arc<RotatingLog>,
}

impl Supervisor {
    /// Start supervising on the current tokio runtime; returns the handle.
    pub fn start(self, gateway_port: u16, orchestrator_port: u16) -> Handle {
        let (tx, rx) = mpsc::unbounded_channel();
        let handle = Handle {
            gateway: upstream(format!("http://127.0.0.1:{gateway_port}")),
            orchestrator: upstream(format!("http://127.0.0.1:{orchestrator_port}")),
            tx,
        };
        let launch = Launch {
            gateway_port,
            orchestrator_port,
            app_secret: new_secret(),
            orchestrator_secret: new_secret(),
        };
        let h = handle.clone();
        tokio::spawn(async move { self.run(launch, h, rx).await });
        handle
    }

    fn log(&self, text: &str) {
        self.app_log.line(&format!("{} supervisor: {text}", unix_now()));
    }

    fn spawn(&self, slot: &mut Slot, launch: &Launch) -> Result<(), String> {
        let mut spec = (self.specs)(slot.which, launch);
        spec.env.extend(self.extra_env.iter().cloned());
        let mut cmd = Command::new(&spec.program);
        cmd.args(&spec.args)
            .current_dir(&spec.cwd)
            .envs(spec.env.iter().map(|(k, v)| (k.as_str(), v.as_str())))
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .kill_on_drop(true);
        #[cfg(unix)]
        cmd.process_group(0);
        let mut child = cmd.spawn().map_err(|e| format!("{}: cannot start {}: {e}", slot.which.name(), spec.program.display()))?;
        let pid = child.id().unwrap_or(0);
        for stream in [child.stdout.take().map(|s| Box::new(s) as Box<dyn tokio::io::AsyncRead + Unpin + Send>),
                       child.stderr.take().map(|s| Box::new(s) as Box<dyn tokio::io::AsyncRead + Unpin + Send>)]
            .into_iter()
            .flatten()
        {
            let log = slot.log.clone();
            let tail = slot.tail.clone();
            tokio::spawn(async move {
                let mut lines = BufReader::new(stream).lines();
                while let Ok(Some(line)) = lines.next_line().await {
                    log.line(&line);
                    if let Ok(mut t) = tail.lock() {
                        t.push_back(line);
                        while t.len() > TAIL_LINES {
                            t.pop_front();
                        }
                    }
                }
            });
        }
        self.log(&format!("{} started pid={pid} port={}", slot.which.name(), slot.port));
        slot.running = Some(Running { child, pid, started: Instant::now() });
        Ok(())
    }

    /// Wait for `GET /health` 200, or the child's exit, or the timeout.
    async fn wait_ready(&self, slot: &mut Slot) -> Result<(), Option<ExitStatus>> {
        let deadline = Instant::now() + self.timing.ready;
        loop {
            if let Some(run) = slot.running.as_mut() {
                if let Ok(Some(status)) = run.child.try_wait() {
                    return Err(Some(status));
                }
            } else {
                return Err(None);
            }
            if let Some((200, _)) = local_http("GET", slot.port, "/health", &[]).await {
                return Ok(());
            }
            if Instant::now() >= deadline {
                return Err(None);
            }
            tokio::time::sleep(self.timing.poll).await;
        }
    }

    /// SIGTERM to the group, the grace period, then SIGKILL.
    async fn stop_slot(&self, slot: &mut Slot) {
        let Some(mut run) = slot.running.take() else { return };
        #[cfg(unix)]
        signal_group(run.pid, libc::SIGTERM);
        #[cfg(not(unix))]
        let _ = run.child.start_kill();
        if tokio::time::timeout(self.timing.stop_grace, run.child.wait()).await.is_err() {
            #[cfg(unix)]
            signal_group(run.pid, libc::SIGKILL);
            let _ = run.child.kill().await;
        }
        #[cfg(unix)]
        if group_alive(run.pid) {
            signal_group(run.pid, libc::SIGKILL);
        }
        self.log(&format!("{} stopped", slot.which.name()));
    }

    /// After an exit: kill what is left of the group, then decide.
    fn after_exit(&self, slot: &mut Slot, status: Option<ExitStatus>) -> Decision {
        let (code, ran) = match slot.running.take() {
            Some(run) => {
                #[cfg(unix)]
                signal_group(run.pid, libc::SIGKILL);
                (status.and_then(|s| s.code()), run.started.elapsed())
            }
            None => (status.and_then(|s| s.code()), Duration::ZERO),
        };
        let d = slot.policy.on_exit(slot.which.name(), code, ran, Instant::now());
        self.log(&format!("{} exited code={code:?} after={}s → {d:?}", slot.which.name(), ran.as_secs()));
        d
    }

    fn give_up(&self, slot: &mut Slot, why: String) {
        let text = format!("{why}.\n\nLast lines of {}.log:\n{}", slot.which.name(), slot.tail_text());
        self.log(&why);
        slot.down = Some(why);
        (self.on_fatal)(text);
    }

    async fn guarded_wait(&self, launch: &Launch) {
        let deadline = Instant::now() + self.timing.inflight_max;
        loop {
            let ans = local_http("GET", launch.orchestrator_port, "/app/inflight", &[(APP_SECRET_HEADER, &launch.app_secret)]).await;
            match ans.as_ref().and_then(|(s, b)| (*s == 200).then(|| parse_inflight(b)).flatten()) {
                Some(0) | None => return,
                Some(n) => self.log(&format!("restart waits for {n} turn(s) in flight")),
            }
            if Instant::now() >= deadline {
                self.log("restart: turns still in flight after the maximum wait, restarting anyway");
                return;
            }
            tokio::time::sleep(Duration::from_secs(2).min(self.timing.inflight_max)).await;
        }
    }

    fn new_port(slot: &mut Slot, launch: &mut Launch, handle: &Handle) {
        let port = crate::tunnel::free_port().unwrap_or(slot.port);
        slot.port = port;
        let url = format!("http://127.0.0.1:{port}");
        match slot.which {
            Which::Gateway => {
                launch.gateway_port = port;
                if let Ok(mut g) = handle.gateway.write() {
                    *g = url;
                }
            }
            Which::Orchestrator => {
                launch.orchestrator_port = port;
                if let Ok(mut g) = handle.orchestrator.write() {
                    *g = url;
                }
            }
        }
    }

    async fn run(self, mut launch: Launch, handle: Handle, mut rx: mpsc::UnboundedReceiver<Cmd>) {
        let mut gw = Slot::new(Which::Gateway, launch.gateway_port, &self.data_dir);
        let mut orch = Slot::new(Which::Orchestrator, launch.orchestrator_port, &self.data_dir);
        let mut wake_due = false;
        loop {
            let mut swap = false;
            // Bring up whatever should run: the gateway first, ready before the orchestrator.
            for which in [Which::Gateway, Which::Orchestrator] {
                if which == Which::Orchestrator && gw.running.is_none() {
                    break;
                }
                let slot = if which == Which::Gateway { &mut gw } else { &mut orch };
                let due = slot.restart_at.map(|t| Instant::now() >= t).unwrap_or(true);
                if slot.running.is_some() || slot.down.is_some() || !due {
                    continue;
                }
                slot.restart_at = None;
                if let Err(e) = self.spawn(slot, &launch) {
                    self.give_up(slot, e);
                    continue;
                }
                match self.wait_ready(slot).await {
                    Ok(()) => self.log(&format!("{} ready", slot.which.name())),
                    Err(status) => {
                        if status.is_none() {
                            self.stop_slot(slot).await;
                            self.log(&format!("{} not ready within {}s", slot.which.name(), self.timing.ready.as_secs()));
                        }
                        let d = self.after_exit(slot, status);
                        swap = self.apply(d, slot, &mut launch, &handle);
                        break;
                    }
                }
            }
            if swap {
                self.swap_and_reset(&mut gw, &mut orch).await;
                continue;
            }
            if wake_due && orch.running.is_some() {
                wake_due = false;
                let ans = local_http("POST", launch.orchestrator_port, "/app/wake", &[(APP_SECRET_HEADER, &launch.app_secret)]).await;
                self.log(&format!("wake → orchestrator: {:?}", ans.map(|(s, _)| s)));
            }
            let next = [gw.restart_at, orch.restart_at].into_iter().flatten().min();
            tokio::select! {
                status = wait_running(&mut gw.running) => {
                    let d = self.after_exit(&mut gw, Some(status));
                    let moved = matches!(d, Decision::NewPort);
                    if self.apply(d, &mut gw, &mut launch, &handle) {
                        self.swap_and_reset(&mut gw, &mut orch).await;
                    } else if moved || gw.down.is_some() {
                        // The orchestrator talks to the gateway's port: restart it with the new one.
                        self.stop_slot(&mut orch).await;
                    }
                }
                status = wait_running(&mut orch.running) => {
                    let d = self.after_exit(&mut orch, Some(status));
                    self.apply(d, &mut orch, &mut launch, &handle);
                }
                _ = sleep_until(next) => {}
                cmd = rx.recv() => match cmd {
                    Some(Cmd::RestartGuarded) => {
                        self.guarded_wait(&launch).await;
                        self.stop_slot(&mut orch).await;
                        self.stop_slot(&mut gw).await;
                        for s in [&mut gw, &mut orch] {
                            s.policy.reset();
                            s.down = None;
                            s.restart_at = None;
                        }
                        self.log("restart: both children stopped, starting again");
                    }
                    Some(Cmd::Wake) => wake_due = true,
                    Some(Cmd::Stop(ack)) => {
                        self.stop_slot(&mut orch).await;
                        self.stop_slot(&mut gw).await;
                        let _ = ack.send(());
                        return;
                    }
                    None => {
                        self.stop_slot(&mut orch).await;
                        self.stop_slot(&mut gw).await;
                        return;
                    }
                },
            }
        }
    }

    /// Apply a decision to `slot`. True when it asks for a restore swap.
    fn apply(&self, d: Decision, slot: &mut Slot, launch: &mut Launch, handle: &Handle) -> bool {
        match d {
            Decision::Restart(after) => {
                slot.restart_at = Some(Instant::now() + after);
                false
            }
            Decision::NewPort => {
                Self::new_port(slot, launch, handle);
                slot.restart_at = None;
                false
            }
            Decision::GiveUp(why) => {
                self.give_up(slot, why);
                false
            }
            Decision::RestoreSwap => true,
        }
    }

    async fn swap_and_reset(&self, gw: &mut Slot, orch: &mut Slot) {
        self.log("restore swap requested: stopping every child");
        self.stop_slot(orch).await;
        self.stop_slot(gw).await;
        (self.restore_swap)();
        for s in [gw, orch] {
            s.policy.reset();
            s.down = None;
            s.restart_at = None;
        }
        self.log("restore swap done: starting again");
    }
}

/// Every 10 s, compare the clocks; after a sleep, ask for the wake-up work.
pub async fn watch_wake(handle: Handle, tick: Duration) {
    let mut gap = WakeGap::default();
    loop {
        if gap.tick(SystemTime::now(), Instant::now()).is_some() {
            handle.send(Cmd::Wake);
        }
        tokio::time::sleep(tick).await;
    }
}

/// The swap file of #761, next to the data directory.
pub fn restore_pending(data_dir: &Path) -> PathBuf {
    data_dir.parent().unwrap_or(data_dir).join("Clodia.restore-pending.json")
}

fn unix_now() -> u64 {
    SystemTime::now().duration_since(SystemTime::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0)
}
