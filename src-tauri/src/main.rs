use std::{
    env,
    fs::{self, File},
    io::{Read, Write},
    net::TcpStream,
    path::PathBuf,
    process::{Child, Command, Stdio},
    sync::Mutex,
    thread,
    time::Duration,
};
use tauri::{Manager, RunEvent, State};

struct BackendManager {
    child: Mutex<Option<Child>>,
    backend_dir: PathBuf,
    data_dir: PathBuf,
    python: PathBuf,
}

fn spawn_backend(backend_dir: &PathBuf, data_dir: &PathBuf, python: &PathBuf) -> Result<Child, String> {
    if TcpStream::connect("127.0.0.1:8000").is_ok() {
        return Err("Port 8000 is already in use. Stop the other local API process before launching Smoke Test.".into());
    }
    let workspace_dir = data_dir.join("workspaces");
    fs::create_dir_all(data_dir).map_err(|e| e.to_string())?;
    fs::create_dir_all(&workspace_dir).map_err(|e| e.to_string())?;
    let log_path = data_dir.join("backend.log");
    let stdout = File::create(&log_path).map_err(|e| e.to_string())?;
    let stderr = stdout.try_clone().map_err(|e| e.to_string())?;
    Command::new(python)
        .args(["-m", "uvicorn", "smoke_test.main:app", "--host", "127.0.0.1", "--port", "8000"])
        .current_dir(backend_dir)
        .env("PYTHONPATH", backend_dir)
        .env("SMOKE_TEST_DATA_DIR", data_dir)
        .env("SMOKE_TEST_WORKSPACE_DIR", workspace_dir)
        .env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::from(stdout))
        .stderr(Stdio::from(stderr))
        .spawn()
        .map_err(|e| format!("Could not start the local API process: {e}"))
}

fn wait_until_ready(child: &mut Child) -> Result<(), String> {
    for _ in 0..60 {
        if let Some(status) = child.try_wait().map_err(|e| e.to_string())? {
            return Err(format!("Local API exited during startup: {status}"));
        }
        if let Ok(mut stream) = TcpStream::connect("127.0.0.1:8000") {
            let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
            let request = b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
            let _ = stream.write_all(request);
            let mut response = String::new();
            if stream.read_to_string(&mut response).is_ok() && response.contains("\"status\":\"ok\"") {
                return Ok(());
            }
        }
        thread::sleep(Duration::from_millis(500));
    }
    Err("Local API did not become healthy within 30 seconds. See backend.log in the application data folder.".into())
}

#[tauri::command]
fn restart_backend(manager: State<'_, BackendManager>) -> Result<(), String> {
    let mut guard = manager.child.lock().map_err(|_| "Backend process lock is unavailable.")?;
    if let Some(mut child) = guard.take() {
        let _ = child.kill();
        let _ = child.wait();
    }
    let mut child = spawn_backend(&manager.backend_dir, &manager.data_dir, &manager.python)?;
    if let Err(error) = wait_until_ready(&mut child) {
        let _ = child.kill();
        return Err(error);
    }
    *guard = Some(child);
    Ok(())
}

fn main() {
    let app = tauri::Builder::default()
        .setup(|app| {
            let manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
            let development_backend = manifest.join("../backend");
            let resource_backend = app.path().resource_dir()?.join("backend");
            let backend_dir = env::var_os("SMOKE_TEST_BACKEND_DIR")
                .map(PathBuf::from)
                .unwrap_or_else(|| if development_backend.join("smoke_test/main.py").exists() { development_backend } else { resource_backend });
            if !backend_dir.join("smoke_test/main.py").exists() {
                return Err("Bundled backend files could not be located.".into());
            }

            let data_dir = app.path().app_data_dir()?;
            fs::create_dir_all(&data_dir)?;
            let bundled_python = backend_dir.join(".venv/bin/python");
            let python = env::var_os("SMOKE_TEST_PYTHON")
                .map(PathBuf::from)
                .unwrap_or_else(|| if bundled_python.exists() { bundled_python } else { PathBuf::from("python3") });

            let mut child = spawn_backend(&backend_dir, &data_dir, &python).map_err(|e| -> Box<dyn std::error::Error> { e.into() })?;
            if let Err(error) = wait_until_ready(&mut child) {
                let _ = child.kill();
                return Err(error.into());
            }
            app.manage(BackendManager { child: Mutex::new(Some(child)), backend_dir, data_dir, python });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![restart_backend])
        .build(tauri::generate_context!())
        .expect("Smoke Test desktop runtime failed");
    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            if let Some(manager) = app_handle.try_state::<BackendManager>() {
                if let Ok(mut guard) = manager.child.lock() {
                    if let Some(mut child) = guard.take() {
                        let _ = child.kill();
                        let _ = child.wait();
                    }
                }
            }
        }
    });
}
