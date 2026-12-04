// Screen geometry for JARVIS screen control: every coordinate conversion lives here, as pure functions,
// so it can be unit-tested without a screen (app/tests/run.sh) and live-checked (`JARVIS --selftest-screen`).
//
// Three coordinate spaces meet in screen control:
//   * global points, top-left origin ("CG space"): what CGEvent clicks and the Accessibility API (AX frames) use.
//     Origin = top-left corner of the PRIMARY display (the one with the menu bar); y grows downward.
//   * AppKit points, bottom-left origin: NSScreen.frame, NSWindow.frame, NSEvent.mouseLocation. Origin = bottom-left
//     of the primary display; y grows upward. Flip: y_cg = primaryHeight - y_appkit (primaryHeight = height of the
//     primary display, NOT of NSScreen.main, which is whichever screen holds the key window).
//   * screenshot pixels: the image the brain looks at. A Retina capture is 2x the point size, and an image larger
//     than the model's limit is shrunk again by the API before the model sees it. So coordinates the model reads off
//     a screenshot are NOT screen points. ShotMap records exactly which display rectangle an image covers and at
//     what size, and converts image pixels back to global points.
import CoreGraphics

enum Geometry {
    /// Largest screenshot we send: small enough that no vision API resizes it again (long edge <= 1280 and
    /// <= 1.15 megapixels), so the pixel the model names is the pixel we mapped.
    static let maxLongEdge: CGFloat = 1280
    static let maxPixels: CGFloat = 1_150_000

    /// Integer image size with the display's aspect ratio that fits both limits (never upscales).
    static func imageSize(forPoints size: CGSize, maxLongEdge: CGFloat = maxLongEdge, maxPixels: CGFloat = maxPixels) -> CGSize {
        guard size.width > 0, size.height > 0 else { return .zero }
        var scale = min(1, maxLongEdge / max(size.width, size.height))
        scale = min(scale, (maxPixels / (size.width * size.height)).squareRoot())
        return CGSize(width: (size.width * scale).rounded(.down), height: (size.height * scale).rounded(.down))
    }

    // MARK: AppKit (bottom-left) <-> global (top-left)

    static func appKitToGlobal(_ p: CGPoint, primaryHeight: CGFloat) -> CGPoint {
        CGPoint(x: p.x, y: primaryHeight - p.y)
    }

    static func globalToAppKit(_ p: CGPoint, primaryHeight: CGFloat) -> CGPoint {
        CGPoint(x: p.x, y: primaryHeight - p.y)
    }

    /// An AppKit rectangle (NSScreen.frame / NSWindow.frame) as a global top-left rectangle.
    static func appKitRectToGlobal(_ r: CGRect, primaryHeight: CGFloat) -> CGRect {
        CGRect(x: r.minX, y: primaryHeight - r.maxY, width: r.width, height: r.height)
    }

    /// A global point as a position inside a borderless window (layer coordinates, bottom-left of the window = 0,0).
    static func globalToWindow(_ p: CGPoint, windowFrame: CGRect, primaryHeight: CGFloat) -> CGPoint {
        let a = globalToAppKit(p, primaryHeight: primaryHeight)
        return CGPoint(x: a.x - windowFrame.minX, y: a.y - windowFrame.minY)
    }

    // MARK: clicking an Accessibility element

    /// Where to click an element: the centre of the part of it that is actually visible inside `clip`
    /// (window ∩ scroll areas ∩ displays). nil when less than 2x2 points of it is visible, i.e. it is scrolled
    /// away or covered by the window edge — clicking its stale centre would hit something else above or below.
    static func clickPoint(frame: CGRect, clip: CGRect) -> CGPoint? {
        let v = frame.intersection(clip)
        guard !v.isNull, v.width >= 2, v.height >= 2 else { return nil }
        return CGPoint(x: v.midX, y: v.midY)
    }
}

/// Maps pixels of one screenshot back to global screen points.
struct ShotMap: Equatable {
    /// The display area the image shows, in global top-left points (CGDisplayBounds).
    let display: CGRect
    /// The image size in pixels, as the model receives it.
    let image: CGSize

    /// Image pixel (top-left origin) -> global point. nil when outside the image.
    func toGlobal(_ p: CGPoint) -> CGPoint? {
        guard image.width > 0, image.height > 0, p.x >= 0, p.y >= 0, p.x <= image.width, p.y <= image.height else { return nil }
        let x = display.minX + p.x * display.width / image.width
        let y = display.minY + p.y * display.height / image.height
        // stay inside the display even for the very last pixel row/column
        return CGPoint(x: min(x, display.maxX - 1), y: min(y, display.maxY - 1))
    }

    /// Global point -> image pixel (for tests and for telling the model where an element is).
    func toImage(_ g: CGPoint) -> CGPoint {
        CGPoint(x: (g.x - display.minX) * image.width / display.width, y: (g.y - display.minY) * image.height / display.height)
    }
}
