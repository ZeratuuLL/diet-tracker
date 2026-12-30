// Draws the two app icons. Run `xcrun swift icons.swift` in this folder after a change and commit the results.
import AppKit

let side = 1024.0
let sRGB = CGColorSpace(name: CGColorSpace.sRGB)!

func color(_ hex: Int) -> CGColor {
    CGColor(colorSpace: sRGB, components: [16, 8, 0].map { Double(hex >> $0 & 0xFF) / 255 } + [1])!
}

/// A plate whose rim is split like a day's protein, fat and carbs, with a leaf on it.
func draw(top: Int, bottom: Int, rim: [Int], leaf: Int, test: Bool, to path: String) {
    let context = CGContext(data: nil, width: Int(side), height: Int(side), bitsPerComponent: 8, bytesPerRow: 0,
                            space: sRGB, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    let gradient = CGGradient(colorsSpace: sRGB, colors: [color(top), color(bottom)] as CFArray, locations: nil)!
    context.drawLinearGradient(gradient, start: CGPoint(x: 0, y: side), end: CGPoint(x: side, y: 0), options: [])

    let band = test ? 300.0 : 0
    let center = CGPoint(x: side / 2, y: band + (side - band) / 2)
    let size = test ? 0.74 : 1  // of the plate
    let radius = 296 * size, width = 92 * size
    context.setLineWidth(width)
    context.setLineCap(.round)
    // Round ends reach half the line's width further, so each part gives that up and the gap at both ends.
    let trim = (width / 2 + 15 * size) / radius
    var from = Double.pi / 2
    for (share, hex) in zip([0.40, 0.33, 0.27], rim) {
        let to = from - share * 2 * .pi
        context.setStrokeColor(color(hex))
        context.addArc(center: center, radius: radius, startAngle: from - trim, endAngle: to + trim, clockwise: true)
        context.strokePath()
        from = to
    }

    context.saveGState()
    context.translateBy(x: center.x, y: center.y)
    context.scaleBy(x: size * 1.18, y: size * 1.18)
    context.rotate(by: -.pi / 4)
    let blade = CGMutablePath()
    blade.move(to: CGPoint(x: 0, y: -128))
    blade.addCurve(to: CGPoint(x: 0, y: 172), control1: CGPoint(x: -150, y: -70), control2: CGPoint(x: -112, y: 90))
    blade.addCurve(to: CGPoint(x: 0, y: -128), control1: CGPoint(x: 112, y: 90), control2: CGPoint(x: 150, y: -70))
    context.addPath(blade)
    context.setFillColor(color(0xFFFFFF))
    context.fillPath()
    context.setStrokeColor(color(0xFFFFFF))
    context.setLineWidth(26)
    context.move(to: CGPoint(x: 0, y: -120))
    context.addLine(to: CGPoint(x: 0, y: -186))
    context.strokePath()
    context.setStrokeColor(color(leaf))
    context.setLineWidth(20)
    context.move(to: CGPoint(x: 0, y: -94))
    context.addLine(to: CGPoint(x: 0, y: 76))
    context.strokePath()
    context.restoreGState()

    if test {
        context.setFillColor(color(0x1B1B1F))
        context.fill(CGRect(x: 0, y: 0, width: side, height: band))
        let font = NSFont.systemFont(ofSize: 236, weight: .heavy)
        let line = CTLineCreateWithAttributedString(NSAttributedString(string: "TEST", attributes: [.font: font, .foregroundColor: NSColor.white, .kern: 14]))
        let bounds = CTLineGetBoundsWithOptions(line, .useGlyphPathBounds)
        context.textPosition = CGPoint(x: side / 2 - bounds.midX, y: band / 2 - bounds.midY + 14)
        CTLineDraw(line, context)
    }

    let png = NSBitmapImageRep(cgImage: context.makeImage()!).representation(using: .png, properties: [:])!
    try! png.write(to: URL(filePath: path))
}

draw(top: 0x35B777, bottom: 0x0B6B4B, rim: [0xFFFFFF, 0xFFD35C, 0xA6EBC6], leaf: 0x178A5C, test: false,
     to: "Assets.xcassets/AppIcon.appiconset/icon.png")
draw(top: 0x8E6BF2, bottom: 0x4A2BB0, rim: [0xFFFFFF, 0xFFD35C, 0xCDBBFF], leaf: 0x6442CE, test: true, to: "test-icon.png")
