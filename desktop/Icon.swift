// Render the workstation's folded cube mark at each macOS icon size.
import AppKit

let folder = URL(fileURLWithPath: CommandLine.arguments[1])
for size in [16, 32, 128, 256, 512] {
    for scale in 1...2 {
        let n = size * scale
        let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: n, pixelsHigh: n,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)
        let ctx = NSGraphicsContext.current!.cgContext
        ctx.scaleBy(x: CGFloat(n) / 1024, y: CGFloat(n) / 1024)
        let plate = NSBezierPath(roundedRect: NSRect(x: 98, y: 98, width: 828, height: 828),
                                 xRadius: 190, yRadius: 190)
        func rgb(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat) -> NSColor {
            NSColor(srgbRed: r / 255, green: g / 255, blue: b / 255, alpha: 1)
        }
        ctx.saveGState()
        ctx.setShadow(offset: CGSize(width: 0, height: -14), blur: 22,
                      color: NSColor.black.withAlphaComponent(0.4).cgColor)
        rgb(15, 27, 35).setFill()
        plate.fill()
        ctx.restoreGState()
        NSGradient(starting: rgb(12, 22, 32), ending: rgb(37, 67, 73))!.draw(in: plate, angle: 78)
        rgb(49, 83, 89).setStroke()
        plate.lineWidth = 5
        plate.stroke()
        let line = NSBezierPath()
        line.lineJoinStyle = .round
        line.lineCapStyle = .round
        line.lineWidth = n <= 32 ? 59 : 43
        line.move(to: CGPoint(x: 512, y: 805))
        for (x, y) in [(786, 650), (512, 495), (238, 650), (512, 805)] {
            line.line(to: CGPoint(x: x, y: y))
        }
        line.move(to: CGPoint(x: 238, y: 650))
        for (x, y) in [(238, 370), (512, 215), (786, 370), (786, 510), (512, 355), (238, 510)] {
            line.line(to: CGPoint(x: x, y: y))
        }
        line.move(to: CGPoint(x: 512, y: 495))
        line.line(to: CGPoint(x: 512, y: 215))
        rgb(98, 229, 205).setStroke()
        line.stroke()
        let name = "icon_\(size)x\(size)" + (scale == 2 ? "@2x" : "") + ".png"
        try bitmap.representation(using: .png, properties: [:])!.write(to: folder.appendingPathComponent(name))
        NSGraphicsContext.current = nil
    }
}
