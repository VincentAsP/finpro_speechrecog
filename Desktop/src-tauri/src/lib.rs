mod hotkeys;
mod overlay;
mod sidecar;

use hotkeys::{
    get_hotkeys, handle_shortcut_event, load_hotkeys, register_hotkeys, update_hotkeys,
    HotkeyManager,
};
use overlay::{
    get_overlay_state, set_overlay_click_through, set_overlay_visible, snap_overlay,
    toggle_overlay, OverlayManager,
};
use sidecar::{start_python_server_if_needed, stop_python_server, SidecarState};
use tauri::{Manager, RunEvent, WindowEvent};

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .manage(OverlayManager::default())
        .manage(HotkeyManager::default())
        .manage(SidecarState::default())
        .plugin(tauri_plugin_opener::init())
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, shortcut, event| {
                    handle_shortcut_event(app, shortcut, event.state());
                })
                .build(),
        )
        .setup(|app| {
            let handle = app.handle();
            let sidecar_state = handle.state::<SidecarState>();
            start_python_server_if_needed(&sidecar_state);

            let saved_hotkeys = load_hotkeys(handle);
            if let Ok(mut guard) = handle.state::<HotkeyManager>().0.lock() {
                *guard = saved_hotkeys.clone();
            }
            if let Err(err) = register_hotkeys(handle, &saved_hotkeys) {
                eprintln!("[hotkeys] Initial registration warning: {}", err);
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() == "main" {
                if let WindowEvent::CloseRequested { .. } = event {
                    window.app_handle().exit(0);
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            get_overlay_state,
            toggle_overlay,
            set_overlay_visible,
            set_overlay_click_through,
            snap_overlay,
            get_hotkeys,
            update_hotkeys,
        ])
        .build(tauri::generate_context!())
        .expect("error while running tauri application");

    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            let sidecar_state = app_handle.state::<SidecarState>();
            stop_python_server(&sidecar_state);
        }
    });
}
