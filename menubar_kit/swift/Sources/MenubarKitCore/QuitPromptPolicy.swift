// Pure policy deciding whether quitting the tray app should prompt about active UI-started work.

/// User choice returned by the quit confirmation prompt.
public enum QuitAction: Equatable, Sendable {
  /// Stop active UI-started jobs, then quit the tray app.
  case stopAndQuit
  /// Leave active UI-started jobs running in the background and quit the tray app.
  case keepRunningAndQuit
  /// Cancel quitting and keep the tray app running.
  case cancel
}

/// Pure policy for whether `Quit` must prompt the user before terminating.
public enum QuitPromptPolicy {
  /// Return `true` only when a UI-started job is active; scheduled OS tasks remain as configured.
  public static func promptNeeded(hasActiveUIJob: Bool) -> Bool {
    hasActiveUIJob
  }
}
