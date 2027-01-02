// The weight unit's switch, which stands where weights are shown. It is one setting for all of them, kept by the server.
import SwiftUI

/// The name of a card or a view with the switch beside it, or below it where both have no room, and why a choice may not hold.
struct UnitHead<Name: View>: View {
    @ViewBuilder let name: Name

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 0) { name.fixedSize(); Spacer(minLength: 4); UnitSwitch() }
                VStack(alignment: .leading, spacing: 6) { name; UnitSwitch() }
            }
            UnitNote()
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Small to look at, but each half takes a tap within 44 points.
struct UnitSwitch: View {
    @Environment(DashboardModel.self) private var model
    @ScaledMetric(relativeTo: .footnote) private var scaledWidth = 34.0
    @ScaledMetric(relativeTo: .footnote) private var scaledHeight = 28.0

    var body: some View {
        let width = min(scaledWidth, 60), height = min(scaledHeight, 46), beyond = (x: max(0, 44 - width), y: max(0, (44 - height) / 2))
        HStack(spacing: 0) {
            half("kg", "Kilograms", width, height, .trailing, beyond.x)
            half("lb", "Pounds", width, height, .leading, beyond.x)
        }
        .padding(.vertical, beyond.y)
        .background {
            RoundedRectangle(cornerRadius: 8).fill(Color(.tertiarySystemFill)).padding(.horizontal, beyond.x).padding(.vertical, beyond.y)
        }
        .contentShape(Rectangle())
        .onTapGesture {}  // while it is disabled, none must reach the card
        .padding(.horizontal, -beyond.x).padding(.vertical, -beyond.y)
        .dynamicTypeSize(...DynamicTypeSize.accessibility3)
        .accessibilityElement(children: .contain).accessibilityLabel("Weight unit")
    }

    private func half(_ unit: String, _ name: String, _ width: CGFloat, _ height: CGFloat, _ side: Alignment, _ beyond: CGFloat) -> some View {
        let marked = model.answer?.weightUnit == unit
        return Button { Task { await model.choose(weightUnit: unit) } } label: {  // also the marked one: a lost answer may have set the other
            Text(unit).font(.footnote.weight(marked ? .semibold : .medium)).foregroundStyle(marked ? .primary : .secondary)
                .lineLimit(1).minimumScaleFactor(0.5)
                .frame(width: width - 4, height: height - 4)
                .background(marked ? Color.chosen : .clear, in: RoundedRectangle(cornerRadius: 6))
                .padding(2)
                .frame(width: width + beyond, height: max(height, 44), alignment: side)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain).disabled(model.savesUnit)
        .padding(.vertical, -max(0, (44 - height) / 2))
        .accessibilityLabel(name).accessibilityAddTraits(marked ? .isSelected : [])
    }
}

struct UnitNote: View {
    @Environment(DashboardModel.self) private var model

    var body: some View {
        if let problem = model.unitProblem {
            Text(problem).font(.footnote).foregroundStyle(.red).fixedSize(horizontal: false, vertical: true)
        }
    }
}

extension Color {
    static let chosen = Color(UIColor { $0.userInterfaceStyle == .dark ? .systemGray2 : .white })  // as in the system's switch
}
