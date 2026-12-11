//! Installs Microsoft's WebView2 runtime when Windows lacks it (some Windows 10 PCs, Windows Sandbox).
//! The MSI and setup.exe do this while installing; the Store's MSIX can't run anything at install time, so it
//! carries Microsoft's bootstrapper (scripts/build-msix.mjs) and the app runs it on first start.

use std::process::Command;

use webview2_com::Microsoft::Web::WebView2::Win32::GetAvailableCoreWebView2BrowserVersionString;
use windows_core::{PCWSTR, PWSTR};

const BOOTSTRAPPER: &str = "MicrosoftEdgeWebview2Setup.exe";

pub fn ensure() {
    if installed() {
        return;
    }
    let Some(setup) = std::env::current_exe().ok().and_then(|exe| Some(exe.parent()?.join(BOOTSTRAPPER))) else {
        return;
    };
    // Not silent: the download takes a while, and Microsoft's own progress window shows something is happening.
    if setup.exists() {
        let _ = Command::new(setup).arg("/install").status();
    }
}

fn installed() -> bool {
    let mut version = PWSTR::null();
    let found = unsafe { GetAvailableCoreWebView2BrowserVersionString(PCWSTR::null(), &mut version) }.is_ok()
        && !version.is_null();
    if !version.is_null() {
        webview2_com::take_pwstr(version); // frees it
    }
    found
}
