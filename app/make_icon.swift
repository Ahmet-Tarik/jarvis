// Draws the JARVIS app icon (arc-reactor rings on a dark rounded square) → icon-1024.png
import AppKit

let size: CGFloat = 1024
let img = NSImage(size: NSSize(width: size, height: size))
img.lockFocus()
let ctx = NSGraphicsContext.current!.cgContext
let rect = CGRect(x: 0, y: 0, width: size, height: size).insetBy(dx: 100, dy: 100)   // macOS icon grid margin
let shape = CGPath(roundedRect: rect, cornerWidth: 185, cornerHeight: 185, transform: nil)
ctx.addPath(shape); ctx.clip()
let space = CGColorSpaceCreateDeviceRGB()
func color(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> CGColor { CGColor(red: r, green: g, blue: b, alpha: a) }
let bg = CGGradient(colorsSpace: space, colors: [color(0.05, 0.13, 0.20), color(0.016, 0.03, 0.05)] as CFArray, locations: [0, 1])!
ctx.drawLinearGradient(bg, start: CGPoint(x: 0, y: size), end: CGPoint(x: 0, y: 0), options: [])
let c = CGPoint(x: size / 2, y: size / 2)
let glow = CGGradient(colorsSpace: space, colors: [color(0.31, 0.85, 1, 0.55), color(0.31, 0.85, 1, 0)] as CFArray, locations: [0, 1])!
ctx.drawRadialGradient(glow, startCenter: c, startRadius: 0, endCenter: c, endRadius: 400, options: [])
// outer ring
ctx.setStrokeColor(color(0.31, 0.85, 1)); ctx.setLineWidth(22)
ctx.addArc(center: c, radius: 300, startAngle: 0, endAngle: .pi * 2, clockwise: false); ctx.strokePath()
// segmented ring
ctx.setLineWidth(46); ctx.setStrokeColor(color(0.11, 0.56, 0.72))
for i in 0..<10 {
    let a = CGFloat(i) * (.pi * 2 / 10)
    ctx.addArc(center: c, radius: 222, startAngle: a + 0.09, endAngle: a + .pi * 2 / 10 - 0.09, clockwise: false); ctx.strokePath()
}
// inner ring + core
ctx.setLineWidth(12); ctx.setStrokeColor(color(0.31, 0.85, 1, 0.9))
ctx.addArc(center: c, radius: 150, startAngle: 0, endAngle: .pi * 2, clockwise: false); ctx.strokePath()
let core = CGGradient(colorsSpace: space, colors: [color(0.92, 0.99, 1), color(0.31, 0.85, 1), color(0.05, 0.37, 0.51)] as CFArray, locations: [0, 0.45, 1])!
ctx.drawRadialGradient(core, startCenter: c, startRadius: 0, endCenter: c, endRadius: 118, options: [])
img.unlockFocus()
let rep = NSBitmapImageRep(data: img.tiffRepresentation!)!
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
