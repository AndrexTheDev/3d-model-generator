/// Returns a short shell/build identifier. The web frontend works fully
/// offline without IPC; this command exists so the shell has a real,
/// testable Rust entry point beyond the static frontend.
#[tauri::command]
fn app_info() -> String {
    format!(
        "ModelForge {} desktop shell on {} ({})",
        env!("CARGO_PKG_VERSION"),
        std::env::consts::OS,
        std::env::consts::ARCH
    )
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![app_info])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
