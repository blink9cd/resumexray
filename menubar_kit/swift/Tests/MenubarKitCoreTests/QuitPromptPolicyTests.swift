import Testing

@testable import MenubarKitCore

@Suite("QuitPromptPolicy")
struct QuitPromptPolicyTests {
  @Test("prompt is needed only when a UI-started job is active")
  func promptNeededMatchesActiveUIJob() {
    #expect(QuitPromptPolicy.promptNeeded(hasActiveUIJob: true) == true)
    #expect(QuitPromptPolicy.promptNeeded(hasActiveUIJob: false) == false)
  }

  @Test("quit actions are distinct equatable values")
  func quitActionsAreDistinct() {
    #expect(QuitAction.stopAndQuit != .keepRunningAndQuit)
    #expect(QuitAction.stopAndQuit != .cancel)
    #expect(QuitAction.keepRunningAndQuit != .cancel)
  }
}
