//! "Check for Updates…" (clodia-platform#756): runs `clodia-app update`
//! detached. The shim quits this app, replaces the bundle and relaunches it.

use std::path::PathBuf;

fn home() -> PathBuf {
    std::env::var_os("HOME").map(PathBuf::from).unwrap_or_else(|| PathBuf::from("."))
}

/// `~/.local/bin/clodia-app`, installed by `packaging/macos/install.sh`.
pub fn shim_path() -> PathBuf {
    home().join(".local").join("bin").join("clodia-app")
}

/// What to tell the person when the shim is missing.
pub const MISSING_SHIM: &str = "Updates need the clodia-app command, installed by \
packaging/macos/install.sh. Run the installer again from the Clodia source to restore it.";

/// Start `clodia-app update` outside this process (it will quit the app).
/// Returns the log file it writes to.
pub fn start() -> Result<PathBuf, String> {
    let shim = shim_path();
    if !shim.is_file() {
        return Err(MISSING_SHIM.to_string());
    }
    let logs = home().join("Library").join("Logs").join("Clodia");
    std::fs::create_dir_all(&logs).map_err(|e| e.to_string())?;
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let log = logs.join(format!("update-{stamp}.log"));
    // nohup + background: the shell exits at once, the update survives the
    // app quitting (it is reparented to launchd).
    std::process::Command::new("/bin/sh")
        .arg("-c")
        .arg("nohup \"$0\" update >> \"$1\" 2>&1 &")
        .arg(&shim)
        .arg(&log)
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .spawn()
        .map_err(|e| e.to_string())?;
    Ok(log)
}

/// A JavaScript `alert` for `text`, safe to `eval` in the window.
pub fn alert_js(text: &str) -> String {
    let quoted: String = text
        .chars()
        .flat_map(|c| match c {
            '\\' => vec!['\\', '\\'],
            '\'' => vec!['\\', '\''],
            '\n' => vec!['\\', 'n'],
            '<' => "\\u003c".chars().collect(),
            c if c.is_control() => vec![],
            c => vec![c],
        })
        .collect();
    format!("alert('{quoted}')")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_alert_cannot_break_out_of_its_string() {
        let js = alert_js("it's </script>\nnext");
        assert_eq!(js, "alert('it\\'s \\u003c/script>\\nnext')");
    }

    #[test]
    fn the_shim_lives_in_local_bin() {
        assert!(shim_path().ends_with(".local/bin/clodia-app"));
    }
}
