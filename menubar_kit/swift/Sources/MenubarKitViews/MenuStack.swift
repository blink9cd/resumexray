// The menu's frame: the outer stack, its sections, its action groups, and the Settings
// groups' stack, which own every gap between rows, so no tray picks a spacing number.
//
// Excluded from coverage as a real-host seam: it only lays out the views it is given.
import MenubarKitCore
import SwiftUI

/// Every gap the kit's menu frame draws, in points.
public enum MenuLayout {
  /// Every tray's menu width: the leading column, the 130-point name column and the
  /// 120-point time column leave the detail column about 110 points.
  public static let width: CGFloat = 420
  /// The gap between the outer stack's children: the title, each divider, each section,
  /// and each action row.
  public static let stackSpacing: CGFloat = 6
  /// The outer stack's sideways inset, so a highlight stops short of the window's edge.
  public static let stackHorizontalPadding: CGFloat = 6
  /// The outer stack's inset above the title and below the last row.
  public static let stackVerticalPadding: CGFloat = 4
  /// The gap between a section's heading and rows, as health and status rows sit.
  public static let sectionRowSpacing: CGFloat = 4
  /// The tighter gap for compact waiting rows, in a section with no inset.
  public static let tightRowSpacing: CGFloat = 2
  /// A standard section's own inset above its heading and below its last row.
  public static let sectionVerticalPadding: CGFloat = 2
  /// The gap between a Settings group's heading and switches.
  public static let settingsSpacing: CGFloat = 2
  /// The Settings groups' indent under the Settings row.
  public static let settingsLeadingPadding: CGFloat = 10
  /// The Settings groups' inset above and below.
  public static let settingsVerticalPadding: CGFloat = 2
}

/// Marks a `Divider` emitted by `MenuSection` or `MenuGroup` so `MenuStackLayout` can drop
/// any leading divider when live status or findings sit at the top of the menu.
private struct IsMenuDividerKey: LayoutValueKey {
  static let defaultValue = false
}

/// Vertical stack for `MenuStack` that suppresses leading and consecutive dividers so the
/// first visible `MenuSection` or `MenuGroup` never draws a stray rule at the top edge.
private struct MenuStackLayout: Layout {
  let spacing: CGFloat

  private func visibleIndices(in subviews: Subviews) -> [Int] {
    var result: [Int] = []
    var sawContent = false
    var lastWasDivider = false
    for index in subviews.indices {
      let isDivider = subviews[index][IsMenuDividerKey.self]
      if isDivider {
        guard sawContent, !lastWasDivider else { continue }
        result.append(index)
        lastWasDivider = true
      } else {
        result.append(index)
        sawContent = true
        lastWasDivider = false
      }
    }
    return result
  }

  func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
    let indices = visibleIndices(in: subviews)
    guard !indices.isEmpty else { return .zero }
    let childProposal = ProposedViewSize(width: proposal.width, height: nil)
    var maxWidth: CGFloat = 0
    var totalHeight: CGFloat = 0
    for (offset, index) in indices.enumerated() {
      let size = subviews[index].sizeThatFits(childProposal)
      maxWidth = max(maxWidth, size.width)
      totalHeight += size.height
      if offset > 0 { totalHeight += spacing }
    }
    return CGSize(width: proposal.width ?? maxWidth, height: totalHeight)
  }

  func placeSubviews(
    in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
  ) {
    let indices = visibleIndices(in: subviews)
    let visibleSet = Set(indices)
    let childProposal = ProposedViewSize(width: bounds.width, height: nil)
    let zeroProposal = ProposedViewSize(width: 0, height: 0)
    var yOffset = bounds.minY
    for index in subviews.indices {
      guard visibleSet.contains(index) else {
        subviews[index].place(at: bounds.origin, proposal: zeroProposal)
        continue
      }
      let size = subviews[index].sizeThatFits(childProposal)
      subviews[index].place(
        at: CGPoint(x: bounds.minX, y: yOffset),
        proposal: ProposedViewSize(width: bounds.width, height: size.height))
      yOffset += size.height + spacing
    }
  }
}

/// The menu's outer container, which every tray's menu is drawn in: its children `stackSpacing`
/// apart, inset `stackHorizontalPadding` sideways and `stackVerticalPadding` above and below.
/// Put `MenuSection`s and `MenuGroup`s directly inside; any leading divider on the first
/// visible section or group is suppressed automatically. Apply `menuBarWindow()` outside it.
public struct MenuStack<Content: View>: View {
  private let content: Content

  /// A menu holding `content`, top to bottom.
  public init(@ViewBuilder content: () -> Content) {
    self.content = content()
  }

  public var body: some View {
    MenuStackLayout(spacing: MenuLayout.stackSpacing) {
      content
    }
    // The window brings its own inset; this keeps no empty half row above the first section
    // or below the last row, and no cramped edge beside the highlights.
    .padding(.horizontal, MenuLayout.stackHorizontalPadding)
    .padding(.vertical, MenuLayout.stackVerticalPadding)
  }
}

extension MenuStack where Content == EmptyView {
  /// Every tray's menu width, `MenuLayout.width`, for `menuBarWindow()`.
  public static var width: CGFloat { MenuLayout.width }
}

/// How a section sets its rows, so a tray names a kind and never a number.
public enum SectionRows: Sendable, Equatable {
  /// Health and status rows: `sectionRowSpacing` apart, the section inset
  /// `sectionVerticalPadding` above and below.
  case standard
  /// Compact waiting rows: `tightRowSpacing` apart, with no inset of the section's own.
  case tight

  /// The gap between the heading and each row.
  var spacing: CGFloat {
    switch self {
    case .standard: MenuLayout.sectionRowSpacing
    case .tight: MenuLayout.tightRowSpacing
    }
  }

  /// The section's own inset above its heading and below its last row.
  var verticalPadding: CGFloat {
    switch self {
    case .standard: MenuLayout.sectionVerticalPadding
    case .tight: 0
    }
  }
}

/// A headed section of the menu: a bare divider in the outer stack, then the heading and the
/// rows in a stack of their own, set as `rows` says. Its two parts join the enclosing
/// `MenuStack` as two children, so the divider sits `stackSpacing` from what is above and
/// below it, with no padding of its own. A section with no rows draws what `whenEmpty`
/// says, decided by `SectionFill`: nothing at all, divider included, for `.hide`, or the
/// heading over a `MessageLine` for `.message`.
public struct MenuSection<Content: View>: View {
  private let header: String
  private let rows: SectionRows
  private let fill: SectionFill
  private let content: Content

  /// A section headed `header` holding `content`, its rows set `.standard` (health and
  /// status) or `.tight` (compact waiting rows). `isEmpty` says the section has no
  /// rows to show, and `whenEmpty` what it shows then; both are required, so no section
  /// can be built without answering it.
  public init(
    header: String, rows: SectionRows = .standard, isEmpty: Bool, whenEmpty: WhenEmpty,
    @ViewBuilder content: () -> Content
  ) {
    self.header = header
    self.rows = rows
    self.fill = SectionFill.decide(isEmpty: isEmpty, whenEmpty: whenEmpty)
    self.content = content()
  }

  public var body: some View {
    switch fill {
    case .hidden:
      EmptyView()
    case .content:
      Divider().layoutValue(key: IsMenuDividerKey.self, value: true)
      VStack(alignment: .leading, spacing: rows.spacing) {
        SectionHeading(text: header)
        content
      }
      .padding(.vertical, rows.verticalPadding)
    case .message(let text):
      Divider().layoutValue(key: IsMenuDividerKey.self, value: true)
      VStack(alignment: .leading, spacing: rows.spacing) {
        SectionHeading(text: header)
        MessageLine(text)
      }
      .padding(.vertical, rows.verticalPadding)
    }
  }
}

/// An unheaded group of action rows: a bare divider in the outer stack, then the rows
/// straight in that stack, `stackSpacing` apart.
public struct MenuGroup<Content: View>: View {
  private let content: Content

  /// A group of `content`'s rows under a divider.
  public init(@ViewBuilder content: () -> Content) {
    self.content = content()
  }

  public var body: some View {
    Divider().layoutValue(key: IsMenuDividerKey.self, value: true)
    content
  }
}

/// The Settings disclosure's content: its groups, each a `SectionHeader` and its
/// `SwitchRow`s, `settingsSpacing` apart, indented under the Settings row.
public struct SettingsStack<Content: View>: View {
  private let content: Content

  /// The Settings groups in `content`.
  public init(@ViewBuilder content: () -> Content) {
    self.content = content()
  }

  public var body: some View {
    VStack(alignment: .leading, spacing: MenuLayout.settingsSpacing) {
      content
    }
    .padding(.leading, MenuLayout.settingsLeadingPadding)
    .padding(.vertical, MenuLayout.settingsVerticalPadding)
  }
}

/// The menu's closing group: a divider separating About and Quit from Settings (whether
/// collapsed or expanded), an `About <App>` row opening the standard About panel, and the
/// standard Quit row with Command-Q.
public struct QuitGroup: View {
  private let appName: String?
  private let title: String
  private let aboutAction: @MainActor () -> Void
  private let action: @MainActor () -> Void

  /// A closing group with `About <appName>` (defaulting to the bundle's display name) above
  /// Quit titled `title` (default `"Quit"`), running `aboutAction` / `action`.
  public init(
    appName: String? = nil, title: String = "Quit",
    aboutAction: @escaping @MainActor () -> Void = MenuActions.showAbout,
    action: @escaping @MainActor () -> Void = MenuActions.quit
  ) {
    self.appName = appName
    self.title = title
    self.aboutAction = aboutAction
    self.action = action
  }

  public var body: some View {
    MenuGroup {
      MenuItem(
        title: MenuWords.about(appName ?? MenuActions.defaultAppName), symbol: "info.circle"
      ) { aboutAction() }
      MenuItem(title: title, symbol: "power", shortcut: "q") { action() }
    }
  }
}
