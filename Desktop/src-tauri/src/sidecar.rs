use std::net::{SocketAddr, TcpStream};
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::Duration;

pub struct SidecarState(pub Mutex<Option<Child>>);

impl Default for SidecarState {
    fn default() -> Self {
        Self(Mutex::new(None))
    }
}

fn is_server_running() -> bool {
    let addr: SocketAddr = "127.0.0.1:8000".parse().unwrap();
    TcpStream::connect_timeout(&addr, Duration::from_millis(200)).is_ok()
}

/// Starts the local Python backend if port 8000 is not already listening.
/// - Production: looks for a bundled `teacher-caption-server.exe` beside the app binary.
/// - Development: respects `TLC_PYTHON_BIN` (if set) to spawn uvicorn automatically.
pub fn start_python_server_if_needed(state: &SidecarState) {
    if is_server_running() {
        println!("[sidecar] Python server already running on 127.0.0.1:8000");
        return;
    }

    // 1. Check for bundled sidecar executable next to the Tauri binary
    if let Ok(exe_path) = std::env::current_exe() {
        if let Some(dir) = exe_path.parent() {
            let sidecar_name = if cfg!(windows) {
                "teacher-caption-server.exe"
            } else {
                "teacher-caption-server"
            };
            let candidate = dir.join(sidecar_name);
            if candidate.exists() {
                if let Ok(child) = Command::new(&candidate).spawn() {
                    println!("[sidecar] Spawned bundled server: {:?}", candidate);
                    if let Ok(mut guard) = state.0.lock() {
                        *guard = Some(child);
                    }
                    return;
                }
            }
        }
    }

    // 2. dev auto-launch via TLC_PYTHON_BIN env var
    if let Ok(python_bin) = std::env::var("TLC_PYTHON_BIN") {
        let mut cmd = Command::new(python_bin);
        cmd.args([
            "-m",
            "uvicorn",
            "Python.Whisper.Transcription.server:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ]);
        if let Ok(workdir) = std::env::var("TLC_WORKDIR") {
            cmd.current_dir(workdir);
        }
        if let Ok(child) = cmd.spawn() {
            println!("[sidecar] Spawned dev Python server via TLC_PYTHON_BIN");
            if let Ok(mut guard) = state.0.lock() {
                *guard = Some(child);
            }
        }
    }
}

pub fn stop_python_server(state: &SidecarState) {
    if let Ok(mut guard) = state.0.lock() {
        if let Some(mut child) = guard.take() {
            let _ = child.kill();
            let _ = child.wait();
            println!("[sidecar] Stopped Python server");
        }
    }
}
