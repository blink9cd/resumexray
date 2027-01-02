import AppKit
import MenubarKitCore
import SwiftUI
import Testing

@testable import MenubarKitViews

@Suite("ControlWindowLifecycleSmoke")
@MainActor
struct ControlWindowLifecycleSmokeTests {
  @Test("interactive launch invokes control-window opener and skips standalone menu")
  func interactiveLaunchOpensControlWindow() {
    _ = NSApplication.shared
    var openedCount = 0
    let standalone = StandaloneMenuWindowController(title: "Control Tray")
    let lifecycle = ControlWindowLifecycle(
      openControlWindow: { openedCount += 1 },
      standaloneMenu: standalone)

    lifecycle.handleFinishLaunching(isLaunchAgent: false) { Text("Menu") }

    #expect(openedCount == 1)
    #expect(standalone.window == nil)
  }

  @Test("launch agent stays quiet in menu bar")
  func launchAgentStaysQuiet() {
    _ = NSApplication.shared
    var openedCount = 0
    let standalone = StandaloneMenuWindowController(title: "Quiet Tray")
    let lifecycle = ControlWindowLifecycle(
      openControlWindow: { openedCount += 1 },
      standaloneMenu: standalone)

    lifecycle.handleFinishLaunching(isLaunchAgent: true) { Text("Menu") }

    #expect(openedCount == 0)
    #expect(standalone.window == nil)
  }

  @Test("reopen invokes control-window opener and returns true")
  func reopenOpensControlWindow() {
    _ = NSApplication.shared
    var openedCount = 0
    let standalone = StandaloneMenuWindowController(title: "Reopen Tray")
    let lifecycle = ControlWindowLifecycle(
      openControlWindow: { openedCount += 1 },
      standaloneMenu: standalone)

    let handled = lifecycle.handleReopen { Text("Menu") }

    #expect(handled == true)
    #expect(openedCount == 1)
    #expect(standalone.window == nil)
  }

  @Test("nil control-window opener falls back to standalone menu on launch and reopen")
  func fallbackOpensStandaloneMenu() {
    _ = NSApplication.shared
    let standalone = StandaloneMenuWindowController(title: "Fallback Tray")
    let lifecycle = ControlWindowLifecycle(openControlWindow: nil, standaloneMenu: standalone)

    lifecycle.handleFinishLaunching(isLaunchAgent: false) { Text("Fallback") }
    let firstWindow = standalone.window
    #expect(firstWindow != nil)

    let handled = lifecycle.handleReopen { Text("Fallback") }
    #expect(handled == true)
    #expect(standalone.window === firstWindow)

    firstWindow?.close()
  }

  @Test("quit prompt alert orders buttons and maps modal responses")
  func quitPromptAlertAndResponseMapping() {
    _ = NSApplication.shared
    let labeled = QuitPrompt.alert(appName: "Sample", activeLabel: "Fuzz libfoo")
    #expect(labeled.messageText == "Quit Sample?")
    #expect(labeled.informativeText.contains("Fuzz libfoo"))
    #expect(
      labeled.buttons.map(\.title) == [
        QuitPrompt.stopAndQuitButton,
        QuitPrompt.keepRunningAndQuitButton,
        QuitPrompt.cancelButton,
      ])

    let blank = QuitPrompt.alert(appName: "Sample", activeLabel: "   ")
    #expect(blank.informativeText.contains("Sample"))

    #expect(QuitPrompt.action(for: .alertFirstButtonReturn) == .stopAndQuit)
    #expect(QuitPrompt.action(for: .alertSecondButtonReturn) == .keepRunningAndQuit)
    #expect(QuitPrompt.action(for: .alertThirdButtonReturn) == .cancel)
    #expect(QuitPrompt.action(for: .abort) == .cancel)
  }
}
