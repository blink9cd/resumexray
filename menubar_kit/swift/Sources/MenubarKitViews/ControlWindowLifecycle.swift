// Coordinates interactive launch and Dock reopen routing between an app's unified control
// window and the standalone menu window fallback.
//
// Excluded from coverage as a real-host AppKit seam; verified live by
// MenubarKitViewsSmokeTests.
import MenubarKitCore
import SwiftUI

/// Routes `applicationDidFinishLaunching` and `applicationShouldHandleReopen` to either a
/// registered control-window opener or the standalone menu window fallback.
@MainActor
public final class ControlWindowLifecycle {
  private let openControlWindow: (@MainActor () -> Void)?
  /// Standalone menu window controller used when no control-window opener is registered.
  public let standaloneMenu: StandaloneMenuWindowController

  /// Create a lifecycle coordinator.
  ///
  /// Pass a non-nil `openControlWindow` for apps with a unified control window; pass `nil`
  /// to preserve the standalone menu window fallback used by menu-only trays.
  public init(
    openControlWindow: (@MainActor () -> Void)? = nil,
    standaloneMenu: StandaloneMenuWindowController
  ) {
    self.openControlWindow = openControlWindow
    self.standaloneMenu = standaloneMenu
  }

  /// Handle `applicationDidFinishLaunching`.
  ///
  /// LaunchAgent startups stay quiet in the menu bar; interactive launches open the control
  /// window when registered, otherwise open the standalone menu window.
  public func handleFinishLaunching<Content: View>(
    isLaunchAgent: Bool = LaunchContext.isLaunchAgent(),
    @ViewBuilder menuContent: () -> Content
  ) {
    let action = ControlLaunchRouter.onLaunch(
      isLaunchAgent: isLaunchAgent,
      hasControlWindow: openControlWindow != nil)
    perform(action, menuContent: menuContent)
  }

  /// Handle `applicationShouldHandleReopen` (Dock, Spotlight, or Applications reopen).
  ///
  /// Returns `true` after opening the control window (when registered) or standalone menu.
  @discardableResult
  public func handleReopen<Content: View>(@ViewBuilder menuContent: () -> Content) -> Bool {
    let action = ControlLaunchRouter.onReopen(hasControlWindow: openControlWindow != nil)
    perform(action, menuContent: menuContent)
    return true
  }

  private func perform<Content: View>(
    _ action: LaunchAction,
    @ViewBuilder menuContent: () -> Content
  ) {
    switch action {
    case .stayInMenubar:
      break
    case .openControlWindow:
      openControlWindow?()
    case .openStandaloneMenu:
      standaloneMenu.show(content: menuContent)
    }
  }
}
