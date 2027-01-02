// Presents the 3-button quit confirmation alert when a UI-started job is still active.
//
// Excluded from coverage as a real-host AppKit seam; alert construction and response mapping
// are verified by MenubarKitViewsSmokeTests.
import AppKit
import Foundation
import MenubarKitCore

/// Presents the macOS quit confirmation dialog when a UI-started job is active.
@MainActor
public enum QuitPrompt {
  /// Button title that stops active UI-started jobs before quitting.
  public static let stopAndQuitButton = "Stop & Quit"
  /// Button title that leaves active UI-started jobs running and quits the tray app.
  public static let keepRunningAndQuitButton = "Keep Running & Quit"
  /// Button title that cancels quitting.
  public static let cancelButton = "Cancel"

  /// Ask whether to stop active UI-started work, keep it running, or cancel quitting.
  public static func ask(appName: String, activeLabel: String) -> QuitAction {
    let dialog = alert(appName: appName, activeLabel: activeLabel)
    NSApplication.shared.activate(ignoringOtherApps: true)
    return action(for: dialog.runModal())
  }

  /// Build the 3-button `NSAlert` (`Stop & Quit`, `Keep Running & Quit`, `Cancel`).
  internal static func alert(appName: String, activeLabel: String) -> NSAlert {
    let dialog = NSAlert()
    dialog.alertStyle = .warning
    dialog.messageText = "Quit \(appName)?"
    let trimmed = activeLabel.trimmingCharacters(in: .whitespacesAndNewlines)
    if trimmed.isEmpty {
      dialog.informativeText =
        "A task started from \(appName) is still running. "
        + "Stop it before quitting, or leave it running in the background?"
    } else {
      dialog.informativeText =
        "\"\(trimmed)\" is still running. "
        + "Stop it before quitting, or leave it running in the background?"
    }
    dialog.addButton(withTitle: stopAndQuitButton)
    dialog.addButton(withTitle: keepRunningAndQuitButton)
    let cancel = dialog.addButton(withTitle: cancelButton)
    cancel.keyEquivalent = "\u{1b}"
    return dialog
  }

  /// Map an `NSAlert` modal response to a `QuitAction`.
  internal static func action(for response: NSApplication.ModalResponse) -> QuitAction {
    switch response {
    case .alertFirstButtonReturn:
      return .stopAndQuit
    case .alertSecondButtonReturn:
      return .keepRunningAndQuit
    default:
      return .cancel
    }
  }
}
