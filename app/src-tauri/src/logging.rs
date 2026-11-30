//! `<data>/logs/frontdoor.log`, rotated at 10 MB × 5 (clodia-platform#755).
//! One line per request: method, path WITHOUT query, status, upstream, ms.
//! Headers are never logged.

use std::fs::{File, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

pub struct RotatingLog {
    path: PathBuf,
    max_bytes: u64,
    keep: usize,
    file: Mutex<Option<File>>,
}

impl RotatingLog {
    pub fn new(path: &Path, max_bytes: u64, keep: usize) -> Self {
        if let Some(dir) = path.parent() {
            let _ = std::fs::create_dir_all(dir);
        }
        Self { path: path.to_path_buf(), max_bytes, keep, file: Mutex::new(None) }
    }

    pub fn frontdoor(data_dir: &Path) -> Self {
        Self::new(&data_dir.join("logs").join("frontdoor.log"), 10 * 1024 * 1024, 5)
    }

    fn rotated(&self, n: usize) -> PathBuf {
        let mut name = self.path.as_os_str().to_owned();
        name.push(format!(".{n}"));
        PathBuf::from(name)
    }

    fn rotate(&self) {
        let _ = std::fs::remove_file(self.rotated(self.keep));
        for n in (1..self.keep).rev() {
            let _ = std::fs::rename(self.rotated(n), self.rotated(n + 1));
        }
        let _ = std::fs::rename(&self.path, self.rotated(1));
    }

    /// Append one line. Logging never fails a request: errors are dropped.
    pub fn line(&self, text: &str) {
        let mut guard = match self.file.lock() {
            Ok(g) => g,
            Err(p) => p.into_inner(),
        };
        let too_big = std::fs::metadata(&self.path).map(|m| m.len() >= self.max_bytes).unwrap_or(false);
        if too_big {
            *guard = None;
            self.rotate();
        }
        if guard.is_none() {
            *guard = OpenOptions::new().create(true).append(true).open(&self.path).ok();
        }
        if let Some(f) = guard.as_mut() {
            let _ = writeln!(f, "{text}");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rotates_and_keeps_n_files() {
        let dir = std::env::temp_dir().join(format!("clodia-log-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let log = RotatingLog::new(&dir.join("f.log"), 100, 2);
        for i in 0..40 {
            log.line(&format!("line {i:03} ........................"));
        }
        assert!(dir.join("f.log").exists());
        assert!(dir.join("f.log.1").exists());
        assert!(dir.join("f.log.2").exists());
        assert!(!dir.join("f.log.3").exists());
        let _ = std::fs::remove_dir_all(&dir);
    }
}
