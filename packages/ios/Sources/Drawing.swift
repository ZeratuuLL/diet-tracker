// The drawings of the types of food and exercise, read from icons.svg, which the web page draws from too.
import CoreGraphics
import Foundation

/// One `<symbol>` of the file: its box and its shape.
struct Drawing {
    let box: CGRect
    let path: CGPath

    /// Those in the app, by name.
    static let all = Bundle.main.url(forResource: "icons", withExtension: "svg").flatMap { try? Data(contentsOf: $0) }.map(read) ?? [:]

    /// The drawings of a file by name, without one that cannot be read whole.
    static func read(_ file: Data) -> [String: Drawing] {
        let reader = Reader(), parser = XMLParser(data: file)
        parser.delegate = reader
        return parser.parse() ? reader.drawings : [:]
    }

    /// The shape of a path's `d`, or nil with anything but M, L, H, V, C, S, Q, T and Z.
    static func shape(_ d: String) -> CGPath? {
        let path = CGMutablePath()
        var rest = d[...]
        var at = CGPoint.zero
        var control: (of: Character, at: CGPoint)?  // of the curve before, which S and T go on from
        while let command = rest.drop(while: \.isWhitespace).first {
            rest = rest.drop(while: \.isWhitespace).dropFirst()
            let end = rest.firstIndex { $0.isLetter } ?? rest.endIndex
            guard let numbers = numbers(rest[..<end]) else { return nil }
            rest = rest[end...]

            let kind = Character(command.uppercased()), relative = command.isLowercase
            let counts: [Character: Int] = ["M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "Z": 0]
            guard let count = counts[kind], kind == "M" || !path.isEmpty else { return nil }
            if kind == "Z" {
                guard numbers.isEmpty else { return nil }
                path.closeSubpath()
                (at, control) = (path.currentPoint, nil)
                continue
            }
            guard !numbers.isEmpty, numbers.count % count == 0 else { return nil }
            for start in stride(from: 0, to: numbers.count, by: count) {
                let from = at
                func point(_ index: Int) -> CGPoint {
                    CGPoint(x: numbers[start + index] + (relative ? from.x : 0), y: numbers[start + index + 1] + (relative ? from.y : 0))
                }
                /// The control of the curve before, on the other side of where this one begins.
                func mirrored(_ kind: Character) -> CGPoint {
                    guard let control, control.of == kind else { return from }
                    return CGPoint(x: 2 * from.x - control.at.x, y: 2 * from.y - control.at.y)
                }
                switch kind {
                case "M", "L":
                    at = point(0)
                    if kind == "M", start == 0 { path.move(to: at) } else { path.addLine(to: at) }
                    control = nil
                case "H", "V":
                    let to = numbers[start]
                    at = kind == "H" ? CGPoint(x: to + (relative ? from.x : 0), y: from.y) : CGPoint(x: from.x, y: to + (relative ? from.y : 0))
                    path.addLine(to: at)
                    control = nil
                case "C", "S":
                    let first = kind == "C" ? point(0) : mirrored("C"), second = point(count - 4)
                    at = point(count - 2)
                    path.addCurve(to: at, control1: first, control2: second)
                    control = ("C", second)
                default:
                    let only = kind == "Q" ? point(0) : mirrored("Q")
                    at = point(count - 2)
                    path.addQuadCurve(to: at, control: only)
                    control = ("Q", only)
                }
            }
        }
        return path.isEmpty ? nil : path
    }

    /// "10-.5.5" is 10, -0.5 and 0.5.
    private static func numbers(_ text: Substring) -> [Double]? {
        var numbers: [Double] = [], rest = text
        while let next = rest.firstIndex(where: { !$0.isWhitespace && $0 != "," }) {
            guard let match = rest[next...].prefixMatch(of: #/[+-]?(\d+\.?\d*|\.\d+)/#), let number = Double(match.0) else { return nil }
            numbers.append(number)
            rest = rest[match.range.upperBound...]
        }
        return numbers
    }

    private final class Reader: NSObject, XMLParserDelegate {
        var drawings: [String: Drawing] = [:]
        private var open: (name: String, box: CGRect, path: CGMutablePath)?

        func parser(_ parser: XMLParser, didStartElement element: String, namespaceURI: String?, qualifiedName: String?, attributes: [String: String]) {
            if element == "symbol" {
                let box = Drawing.numbers((attributes["viewBox"] ?? "")[...]) ?? []
                if let name = attributes["id"], box.count == 4 {
                    open = (name, CGRect(x: box[0], y: box[1], width: box[2], height: box[3]), CGMutablePath())
                }
            } else if open != nil {
                if element == "path", let shape = Drawing.shape(attributes["d"] ?? "") { open?.path.addPath(shape) } else { open = nil }
            }
        }

        func parser(_ parser: XMLParser, didEndElement element: String, namespaceURI: String?, qualifiedName: String?) {
            guard element == "symbol", let drawing = open else { return }
            if !drawing.path.isEmpty { drawings[drawing.name] = Drawing(box: drawing.box, path: drawing.path) }
            open = nil
        }
    }
}
