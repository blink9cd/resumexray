// MenuStack layout, QuitGroup About+Quit footer, and MenuActions.showAbout smoke tests.
import AppKit
import MenubarKitCore
import SwiftUI
import Testing

@testable import MenubarKitViews

@Test @MainActor func menuStackSuppressesLeadingDividerButKeepsInteriorDivider() throws {
  let single = MenuStack {
    MenuSection(header: "STATUS", isEmpty: false, whenEmpty: .hide) {
      StatusRow(label: "State", value: "Healthy")
    }
  }
  let withHiddenFirst = MenuStack {
    MenuSection(header: "NEEDS ATTENTION", isEmpty: true, whenEmpty: .hide) {
      StatusRow(label: "Hidden", value: "No")
    }
    MenuSection(header: "STATUS", isEmpty: false, whenEmpty: .hide) {
      StatusRow(label: "State", value: "Healthy")
    }
  }
  let twoSections = MenuStack {
    MenuSection(header: "STATUS", isEmpty: false, whenEmpty: .hide) {
      StatusRow(label: "State", value: "Healthy")
    }
    MenuSection(header: "AGENTS", isEmpty: false, whenEmpty: .hide) {
      StatusRow(label: "Worker", value: "Running")
    }
  }

  let singleSize = NSHostingView(rootView: single.frame(width: MenuLayout.width)).fittingSize
  let hiddenFirstSize = NSHostingView(rootView: withHiddenFirst.frame(width: MenuLayout.width))
    .fittingSize
  let twoSize = NSHostingView(rootView: twoSections.frame(width: MenuLayout.width)).fittingSize

  // A hidden leading section adds no extra height or stray divider above STATUS.
  #expect(abs(singleSize.height - hiddenFirstSize.height) < 0.5)
  // A second visible section adds both its content and an interior divider.
  #expect(twoSize.height > singleSize.height + 20)
}

@Test @MainActor func quitGroupRendersAboutAboveQuitAndShowAboutUsesSeam() {
  var aboutCalls = 0
  let saved = MenuActions.aboutOpener
  defer { MenuActions.aboutOpener = saved }
  MenuActions.aboutOpener = { aboutCalls += 1 }

  MenuActions.showAbout()
  #expect(aboutCalls == 1)

  let withAbout = QuitGroup(appName: "Watchpost", title: "Quit")
  let quitOnly = MenuGroup {
    MenuItem(title: "Quit", symbol: "power", shortcut: "q") {}
  }
  let withAboutHeight = NSHostingView(
    rootView: MenuStack { withAbout }.frame(width: MenuLayout.width)
  ).fittingSize.height
  let quitOnlyHeight = NSHostingView(
    rootView: MenuStack { quitOnly }.frame(width: MenuLayout.width)
  ).fittingSize.height
  // About + Quit is taller than Quit alone by one MenuItem row plus spacing.
  #expect(withAboutHeight > quitOnlyHeight + 16)
}
