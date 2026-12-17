use crate::overlay::{toggle_click_through_internal, toggle_visible_internal};
use serde::{Deserialize, Serialize};
use std::str::FromStr;
use std::sync::Mutex;
use tauri::{AppHandle, Emitter, Manager, State};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HotkeyConfig {
    pub toggle_recording: String,
    pub toggle_overlay: String,
    pub toggle_click_through: String,
}

impl Default for HotkeyConfig {
    fn default() -> Self {
        Self {
            toggle_recording: "Ctrl+Shift+R".to_string(),
            toggle_overlay: "Ctrl+Shift+O".to_string(),
            toggle_click_through: "Ctrl+Shift+L".to_string(),
        }
    }
}

pub struct HotkeyManager(pub Mutex<HotkeyConfig>);

impl Default for HotkeyManager {
    fn default() -> Self {
        Self(Mutex::new(HotkeyConfig::default()))
    }
}

pub fn register_hotkeys(app: &AppHandle, config: &HotkeyConfig) -> Result<(), String> {
    let gs = app.global_shortcut();
    let _ = gs.unregister_all();

    for combo in [
        &config.toggle_recording,
        &config.toggle_overlay,
        &config.toggle_click_through,
    ] {
        let trimmed = combo.trim();
        if trimmed.is_empty() {
            continue;
        }
        let shortcut = Shortcut::from_str(trimmed)
            .map_err(|e| format!("Invalid shortcut '{}': {}", trimmed, e))?;
        gs.register(shortcut)
            .map_err(|e| format!("Failed to register '{}': {}", trimmed, e))?;
    }

    Ok(())
}

pub fn handle_shortcut_event(app: &AppHandle, shortcut: &Shortcut, state: ShortcutState) {
    if state != ShortcutState::Pressed {
        return;
    }

    let config = {
        let manager = app.state::<HotkeyManager>();
        let cfg = match manager.0.lock() {
            Ok(guard) => guard.clone(),
            Err(_) => return,
        };
        cfg
    };

    if Shortcut::from_str(&config.toggle_recording).ok().as_ref() == Some(shortcut) {
        let _ = app.emit("hotkey-toggle-recording", ());
    } else if Shortcut::from_str(&config.toggle_overlay).ok().as_ref() == Some(shortcut) {
        let _ = toggle_visible_internal(app);
    } else if Shortcut::from_str(&config.toggle_click_through).ok().as_ref() == Some(shortcut) {
        let _ = toggle_click_through_internal(app);
    }
}

#[tauri::command]
pub fn get_hotkeys(manager: State<HotkeyManager>) -> Result<HotkeyConfig, String> {
    let guard = manager.0.lock().map_err(|e| e.to_string())?;
    Ok(guard.clone())
}

#[tauri::command]
pub fn update_hotkeys(
    app: AppHandle,
    manager: State<HotkeyManager>,
    config: HotkeyConfig,
) -> Result<HotkeyConfig, String> {
    register_hotkeys(&app, &config)?;
    let mut guard = manager.0.lock().map_err(|e| e.to_string())?;
    *guard = config.clone();
    Ok(config)
}
