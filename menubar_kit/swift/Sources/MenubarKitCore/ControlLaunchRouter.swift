// Pure launch and Dock-reopen routing for menu-bar apps with an optional unified control window.

/// What a menu-bar app should open (if anything) on launch or Dock reopen.
public enum LaunchAction: Equatable, Sendable {
  /// Stay quiet in the menu bar without opening any window.
  case stayInMenubar
  /// Open or focus the app's unified control window.
  case openControlWindow
  /// Open or focus the standalone menu window fallback.
  case openStandaloneMenu
}

/// Pure routing decisions for interactive launch and Dock reopen lifecycle events.
public enum ControlLaunchRouter {
  /// Decide what to open on `applicationDidFinishLaunching`.
  ///
  /// LaunchAgent startups always stay quiet in the menu bar; interactive launches open the
  /// unified control window when registered, otherwise fall back to the standalone menu.
  public static func onLaunch(isLaunchAgent: Bool, hasControlWindow: Bool) -> LaunchAction {
    if isLaunchAgent {
      return .stayInMenubar
    }
    return onReopen(hasControlWindow: hasControlWindow)
  }

  /// Decide what to open on `applicationShouldHandleReopen` (Dock, Spotlight, or Applications).
  public static func onReopen(hasControlWindow: Bool) -> LaunchAction {
    hasControlWindow ? .openControlWindow : .openStandaloneMenu
  }
}
