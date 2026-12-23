//! Start at login. The autostart plugin writes a login item (macOS), a .desktop file (Linux) or the Run registry
//! key (Windows). The Microsoft Store's MSIX can't use the Run key (Windows keeps a packaged app's registry writes
//! private), so there the switch drives the start-up task the manifest declares (msix/AppxManifest.xml).

use tauri::AppHandle;
use tauri_plugin_autostart::ManagerExt;

/// Whether Ferry starts at login.
#[tauri::command]
pub async fn autostart_enabled(app: AppHandle) -> Result<bool, String> {
    #[cfg(windows)]
    if startup_task::packaged() {
        return startup_task::enabled().map_err(|e| e.to_string());
    }
    app.autolaunch().is_enabled().map_err(|e| e.to_string())
}

/// Turns start at login on or off and returns whether it is on now: false after turning it on means Windows
/// blocks it (turned off in Settings > Apps > Startup, or by policy).
#[tauri::command]
pub async fn autostart_set(app: AppHandle, enabled: bool) -> Result<bool, String> {
    #[cfg(windows)]
    if startup_task::packaged() {
        return startup_task::set(enabled).map_err(|e| e.to_string());
    }
    let manager = app.autolaunch();
    if enabled { manager.enable() } else { manager.disable() }.map_err(|e| e.to_string())?;
    manager.is_enabled().map_err(|e| e.to_string())
}

/// Whether this launch is a start at login, so the window stays hidden in the tray.
pub fn launched_at_login() -> bool {
    #[cfg(windows)]
    if startup_task::packaged() {
        return startup_task::launched_at_login();
    }
    std::env::args().any(|a| a == "--minimized")
}

#[cfg(windows)]
mod startup_task {
    use windows::core::{Result, HSTRING};
    use windows::ApplicationModel::Activation::ActivationKind;
    use windows::ApplicationModel::{AppInstance, Package, StartupTask, StartupTaskState};

    /// The TaskId in msix/AppxManifest.xml.
    const TASK_ID: &str = "FerryStartup";

    /// Running from the MSIX: only packaged apps have a package identity.
    pub fn packaged() -> bool {
        Package::Current().is_ok()
    }

    fn task() -> Result<StartupTask> {
        StartupTask::GetAsync(&HSTRING::from(TASK_ID))?.join()
    }

    fn on(state: StartupTaskState) -> bool {
        state == StartupTaskState::Enabled || state == StartupTaskState::EnabledByPolicy
    }

    pub fn enabled() -> Result<bool> {
        Ok(on(task()?.State()?))
    }

    pub fn set(enabled: bool) -> Result<bool> {
        let task = task()?;
        if enabled {
            // Returns DisabledByUser or DisabledByPolicy unchanged: only Settings > Apps > Startup can undo those.
            return Ok(on(task.RequestEnableAsync()?.join()?));
        }
        task.Disable()?; // a no-op under EnabledByPolicy
        Ok(on(task.State()?))
    }

    pub fn launched_at_login() -> bool {
        AppInstance::GetActivatedEventArgs()
            .and_then(|args| args.Kind())
            .is_ok_and(|kind| kind == ActivationKind::StartupTask)
    }
}
