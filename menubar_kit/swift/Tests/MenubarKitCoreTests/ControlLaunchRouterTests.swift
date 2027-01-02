import Testing

@testable import MenubarKitCore

@Suite("ControlLaunchRouter")
struct ControlLaunchRouterTests {
  @Test("launch agent always stays in menu bar")
  func launchAgentStaysQuiet() {
    #expect(
      ControlLaunchRouter.onLaunch(isLaunchAgent: true, hasControlWindow: true) == .stayInMenubar)
    #expect(
      ControlLaunchRouter.onLaunch(isLaunchAgent: true, hasControlWindow: false) == .stayInMenubar)
  }

  @Test("interactive launch and reopen prefer control window when registered")
  func interactivePrefersControlWindow() {
    #expect(
      ControlLaunchRouter.onLaunch(isLaunchAgent: false, hasControlWindow: true)
        == .openControlWindow)
    #expect(ControlLaunchRouter.onReopen(hasControlWindow: true) == .openControlWindow)
    #expect(
      ControlLaunchRouter.onLaunch(isLaunchAgent: false, hasControlWindow: false)
        == .openStandaloneMenu)
    #expect(ControlLaunchRouter.onReopen(hasControlWindow: false) == .openStandaloneMenu)
  }
}
