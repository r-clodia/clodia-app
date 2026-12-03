//! `<data>/app.toml`: where the front door listens and where the backend is
//! (clodia-platform#755, ADR 0001 §8).

use serde::Deserialize;
use std::path::{Path, PathBuf};

/// The template written on first launch. Same keys and defaults as the
/// structs below; the comments are the documentation a person reads.
pub const DEFAULT_TOML: &str = r#"# Clodia desktop app configuration (clodia-platform#755).

[frontdoor]
port = 7842                 # bound on 127.0.0.1 only

[backend]
mode = "containers"         # "containers" (today's stack, here or over ssh) or "native" (#749)
ssh_host = ""               # "" = containers on this machine; else an ssh destination, e.g. "terra"
orchestrator_port = 7842    # host port of the ingress on the backend machine
gateway_port = 7849         # host port of clodia-tools on the backend machine
tools_ui_token_file = ""    # optional file holding CLODIA_TOOLS_UI_TOKEN; "" = pass the person's bearer

[native]                    # used with mode = "native": the app runs the backends itself
source_dir = ""             # clodia-app checkout; "" = the one the installer builds from
python = ""                 # interpreter for both; "" = <source_dir>/<component>/.venv/bin/python
"#;

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct AppConfig {
    pub frontdoor: FrontdoorConfig,
    pub backend: BackendConfig,
    pub native: NativeConfig,
}

/// `[native]`: where the backends come from when the app runs them (#749).
#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Default)]
#[serde(default, deny_unknown_fields)]
pub struct NativeConfig {
    pub source_dir: String,
    pub python: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct FrontdoorConfig {
    pub port: u16,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct BackendConfig {
    pub mode: String,
    pub ssh_host: String,
    pub orchestrator_port: u16,
    pub gateway_port: u16,
    pub tools_ui_token_file: String,
}

impl Default for AppConfig {
    fn default() -> Self {
        Self { frontdoor: FrontdoorConfig::default(), backend: BackendConfig::default(), native: NativeConfig::default() }
    }
}

impl Default for FrontdoorConfig {
    fn default() -> Self {
        Self { port: 7842 }
    }
}

impl Default for BackendConfig {
    fn default() -> Self {
        Self {
            mode: "containers".into(),
            ssh_host: String::new(),
            orchestrator_port: 7842,
            gateway_port: 7849,
            tools_ui_token_file: String::new(),
        }
    }
}

impl AppConfig {
    pub fn parse(text: &str) -> Result<Self, String> {
        toml::from_str(text).map_err(|e| format!("app.toml: {e}"))
    }

    /// Read `path`, writing the default template first if it does not exist.
    pub fn load_or_create(path: &Path) -> Result<Self, String> {
        if !path.exists() {
            if let Some(dir) = path.parent() {
                std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
            }
            std::fs::write(path, DEFAULT_TOML).map_err(|e| format!("{}: {e}", path.display()))?;
        }
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        Self::parse(&text)
    }

    pub fn is_remote(&self) -> bool {
        !self.is_native() && !self.backend.ssh_host.trim().is_empty()
    }

    /// The app runs the gateway and the orchestrator itself (#749).
    pub fn is_native(&self) -> bool {
        self.backend.mode.trim() == "native"
    }

    /// `mode` is one of the two known values.
    pub fn mode_problem(&self) -> Option<String> {
        match self.backend.mode.trim() {
            "containers" | "native" => None,
            other => Some(format!("app.toml: [backend] mode = \"{other}\" is neither \"containers\" nor \"native\"")),
        }
    }

    /// The source checkout of the native backends: `[native] source_dir`, or
    /// the installer's (`~/Library/Caches/Clodia/src` on macOS).
    pub fn native_source(&self) -> PathBuf {
        let s = self.native.source_dir.trim();
        if !s.is_empty() {
            return PathBuf::from(s);
        }
        let home = std::env::var_os("HOME").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("."));
        home.join("Library").join("Caches").join("Clodia").join("src")
    }

    pub fn native_python(&self) -> Option<PathBuf> {
        let p = self.native.python.trim();
        (!p.is_empty()).then(|| PathBuf::from(p))
    }

    /// Same machine with the ingress still on the front door's port: the two
    /// cannot share it. The message says how to move the ingress.
    pub fn same_machine_conflict(&self) -> Option<String> {
        if self.is_native() || self.is_remote() || self.backend.orchestrator_port != self.frontdoor.port {
            return None;
        }
        Some(format!(
            "The Clodia stack on this machine already uses port {port}.\n\n\
             Move its ingress to another port, then start the app again:\n\
             1. set AGENT_SERVER_PORT=7852 in the stack's .env;\n\
             2. run `docker compose up -d ingress`;\n\
             3. set orchestrator_port = 7852 under [backend] in app.toml.",
            port = self.frontdoor.port
        ))
    }

    /// The UI token for `/tools`, if a file is configured.
    pub fn tools_ui_token(&self) -> Result<Option<String>, String> {
        let file = self.backend.tools_ui_token_file.trim();
        if file.is_empty() {
            return Ok(None);
        }
        let token = std::fs::read_to_string(file).map_err(|e| format!("{file}: {e}"))?;
        let token = token.trim().to_string();
        if token.is_empty() {
            return Err(format!("{file} is empty"));
        }
        Ok(Some(token))
    }
}

/// `~/Library/Application Support/Clodia`, `%LOCALAPPDATA%\Clodia`, or
/// `$XDG_DATA_HOME/Clodia` (ADR 0001 §8).
pub fn data_dir() -> PathBuf {
    let home = std::env::var_os("HOME").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("."));
    if cfg!(target_os = "macos") {
        home.join("Library").join("Application Support").join("Clodia")
    } else if cfg!(windows) {
        std::env::var_os("LOCALAPPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| home.join("AppData").join("Local"))
            .join("Clodia")
    } else {
        std::env::var_os("XDG_DATA_HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|| home.join(".local").join("share"))
            .join("Clodia")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_template_is_the_defaults() {
        assert_eq!(AppConfig::parse(DEFAULT_TOML).unwrap(), AppConfig::default());
    }

    #[test]
    fn unknown_keys_are_an_error_not_a_silent_default() {
        assert!(AppConfig::parse("[backend]\nssh_hots = \"terra\"\n").is_err());
    }

    #[test]
    fn same_machine_on_the_same_port_is_refused_with_the_fix() {
        let c = AppConfig::default();
        let msg = c.same_machine_conflict().expect("conflict");
        assert!(msg.contains("AGENT_SERVER_PORT=7852"));
        let mut moved = c.clone();
        moved.backend.orchestrator_port = 7852;
        assert!(moved.same_machine_conflict().is_none());
        let mut remote = c;
        remote.backend.ssh_host = "terra".into();
        assert!(remote.same_machine_conflict().is_none());
    }

    #[test]
    fn native_mode() {
        let c = AppConfig::parse("[backend]\nmode = \"native\"\nssh_host = \"terra\"\n[native]\nsource_dir = \"/src\"\n").unwrap();
        assert!(c.is_native());
        assert!(!c.is_remote());                       // native ignores ssh_host
        assert!(c.same_machine_conflict().is_none());  // no ingress to collide with
        assert_eq!(c.native_source(), PathBuf::from("/src"));
        assert!(c.native_python().is_none());
        assert!(AppConfig::parse("[backend]\nmode = \"nativ\"\n").unwrap().mode_problem().is_some());
        assert!(AppConfig::default().mode_problem().is_none());
    }

    #[test]
    fn load_creates_the_template_once() {
        let dir = std::env::temp_dir().join(format!("clodia-cfg-{}", std::process::id()));
        let path = dir.join("app.toml");
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(AppConfig::load_or_create(&path).unwrap(), AppConfig::default());
        std::fs::write(&path, "[backend]\nssh_host = \"terra\"\n").unwrap();
        assert!(AppConfig::load_or_create(&path).unwrap().is_remote());
        let _ = std::fs::remove_dir_all(&dir);
    }
}
