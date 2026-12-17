use serde::Serialize;
use std::sync::Mutex;
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, Position, State};

#[derive(Debug, Clone, Serialize)]
pub struct OverlayState {
    pub visible: bool,
    pub click_through: bool,
}

impl Default for OverlayState {
    fn default() -> Self {
        Self {
            visible: false,
            click_through: false,
        }
    }
}

pub struct OverlayManager(pub Mutex<OverlayState>);

impl Default for OverlayManager {
    fn default() -> Self {
        Self(Mutex::new(OverlayState::default()))
    }
}

fn emit_state(app: &AppHandle, state: &OverlayState) {
    let _ = app.emit("overlay-state-changed", state);
}

pub fn set_visible_internal(app: &AppHandle, visible: bool) -> Result<OverlayState, String> {
    let window = app
        .get_webview_window("overlay")
        .ok_or_else(|| "Overlay window not found".to_string())?;

    if visible {
        window.show().map_err(|e| e.to_string())?;
    } else {
        window.hide().map_err(|e| e.to_string())?;
    }

    let manager = app.state::<OverlayManager>();
    let snapshot = {
        let mut guard = manager.0.lock().map_err(|e| e.to_string())?;
        guard.visible = visible;
        guard.clone()
    };
    emit_state(app, &snapshot);
    Ok(snapshot)
}

pub fn toggle_visible_internal(app: &AppHandle) -> Result<OverlayState, String> {
    let current = {
        let manager = app.state::<OverlayManager>();
        let guard = manager.0.lock().map_err(|e| e.to_string())?;
        guard.visible
    };
    set_visible_internal(app, !current)
}

pub fn set_click_through_internal(
    app: &AppHandle,
    enabled: bool,
) -> Result<OverlayState, String> {
    let window = app
        .get_webview_window("overlay")
        .ok_or_else(|| "Overlay window not found".to_string())?;

    window
        .set_ignore_cursor_events(enabled)
        .map_err(|e| e.to_string())?;

    let manager = app.state::<OverlayManager>();
    let snapshot = {
        let mut guard = manager.0.lock().map_err(|e| e.to_string())?;
        guard.click_through = enabled;
        guard.clone()
    };
    emit_state(app, &snapshot);
    Ok(snapshot)
}

pub fn toggle_click_through_internal(app: &AppHandle) -> Result<OverlayState, String> {
    let current = {
        let manager = app.state::<OverlayManager>();
        let guard = manager.0.lock().map_err(|e| e.to_string())?;
        guard.click_through
    };
    set_click_through_internal(app, !current)
}

#[tauri::command]
pub fn get_overlay_state(manager: State<OverlayManager>) -> Result<OverlayState, String> {
    let guard = manager.0.lock().map_err(|e| e.to_string())?;
    Ok(guard.clone())
}

#[tauri::command]
pub fn toggle_overlay(app: AppHandle) -> Result<OverlayState, String> {
    toggle_visible_internal(&app)
}

#[tauri::command]
pub fn set_overlay_visible(app: AppHandle, visible: bool) -> Result<OverlayState, String> {
    set_visible_internal(&app, visible)
}

#[tauri::command]
pub fn set_overlay_click_through(app: AppHandle, enabled: bool) -> Result<OverlayState, String> {
    set_click_through_internal(&app, enabled)
}

#[tauri::command]
pub fn snap_overlay(app: AppHandle, position: String) -> Result<(), String> {
    let window = app
        .get_webview_window("overlay")
        .ok_or_else(|| "Overlay window not found".to_string())?;

    let monitor = window
        .current_monitor()
        .map_err(|e| e.to_string())?
        .ok_or_else(|| "No active monitor found".to_string())?;

    let mon_pos = monitor.position();
    let mon_size = monitor.size();
    let win_size = window.outer_size().map_err(|e| e.to_string())?;
    let margin: i32 = 24;

    let left = mon_pos.x + margin;
    let center_x = mon_pos.x + (mon_size.width as i32 - win_size.width as i32) / 2;
    let right = mon_pos.x + mon_size.width as i32 - win_size.width as i32 - margin;

    let top = mon_pos.y + margin;
    let bottom = mon_pos.y + mon_size.height as i32 - win_size.height as i32 - margin - 40;

    let (x, y) = match position.as_str() {
        "top-left" => (left, top),
        "top-center" => (center_x, top),
        "top-right" => (right, top),
        "bottom-left" => (left, bottom),
        "bottom-right" => (right, bottom),
        _ => (center_x, bottom), // default: bottom-center
    };

    window
        .set_position(Position::Physical(PhysicalPosition::new(x, y)))
        .map_err(|e| e.to_string())
}
