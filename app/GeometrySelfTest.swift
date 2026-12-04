// Self-test for Geometry.swift. Two parts:
//   unit()  — fixed numbers, no screen needed (run by app/tests/run.sh and by `JARVIS --selftest-screen`);
//   live()  — compares AppKit's and CoreGraphics' own view of THIS Mac's displays and mouse through our conversions.
//             Needs no permission and never clicks.
import AppKit

enum GeometrySelfTest {
    private static func near(_ a: CGPoint, _ b: CGPoint, _ tol: CGFloat = 0.51) -> Bool { abs(a.x - b.x) <= tol && abs(a.y - b.y) <= tol }

    /// Returns (passed, failures).
    static func unit() -> (Int, [String]) {
        var passed = 0
        var fails: [String] = []
        func check(_ ok: Bool, _ name: String) { if ok { passed += 1 } else { fails.append(name) } }

        // --- the bug, reproduced: old pipeline on the user's MacBook Pro, display scaled to 1800x1169 pt (Retina 2x,
        // so screencapture gives 3600x2338 px). sips -Z 1568 -> 1568x1018, then the vision API shrinks anything over
        // ~1.15 MP: 1568x1018 = 1.6 MP -> ~1331x864. The model reads (x,y) off that image and the old code clicked
        // those numbers as screen points.
        for pts in [CGSize(width: 1800, height: 1169), CGSize(width: 1512, height: 982)] {
            let sipsW = 1568.0, sipsH = (1568.0 * pts.height / pts.width).rounded()
            let apiScale = (1_150_000 / (sipsW * sipsH)).squareRoot()
            let modelSees = CGSize(width: (sipsW * apiScale).rounded(.down), height: (sipsH * apiScale).rounded(.down))
            let target = CGPoint(x: pts.width / 2, y: pts.height - 80)   // a button near the bottom of the screen
            let modelSays = CGPoint(x: target.x * modelSees.width / pts.width, y: target.y * modelSees.height / pts.height)
            let oldMiss = target.y - modelSays.y                          // old code clicked modelSays as points
            check(oldMiss > 100, "old pipeline on \(pts) should miss by >100pt vertically near the bottom (got \(oldMiss))")
            let fixedMap = ShotMap(display: CGRect(origin: .zero, size: pts), image: modelSees)
            check(near(fixedMap.toGlobal(modelSays)!, target, 1.5), "ShotMap fixes the same click on \(pts)")
        }

        // --- screenshot size we now produce ---
        for s in [CGSize(width: 1512, height: 982), CGSize(width: 1728, height: 1117), CGSize(width: 2560, height: 1440),
                  CGSize(width: 1280, height: 800), CGSize(width: 1080, height: 1920), CGSize(width: 800, height: 600)] {
            let img = Geometry.imageSize(forPoints: s)
            check(max(img.width, img.height) <= Geometry.maxLongEdge, "long edge limit for \(s)")
            check(img.width * img.height <= Geometry.maxPixels, "pixel limit for \(s)")
            check(img.width <= s.width && img.height <= s.height, "never upscales \(s)")
            check(abs(img.width / img.height - s.width / s.height) < 0.01, "keeps aspect for \(s)")
        }
        check(Geometry.imageSize(forPoints: CGSize(width: 1512, height: 982)) == CGSize(width: 1280, height: 831), "14in MBP -> 1280x831")

        // --- ShotMap: corners and centre, on the primary display and on displays with an offset origin ---
        let displays = [CGRect(x: 0, y: 0, width: 1512, height: 982),          // built-in, primary
                        CGRect(x: 1512, y: -200, width: 1920, height: 1080),   // external to the right, raised
                        CGRect(x: -2560, y: 0, width: 2560, height: 1440)]     // external to the left
        for d in displays {
            let m = ShotMap(display: d, image: Geometry.imageSize(forPoints: d.size))
            check(near(m.toGlobal(.zero)!, CGPoint(x: d.minX, y: d.minY)), "top-left corner \(d)")
            check(near(m.toGlobal(CGPoint(x: m.image.width / 2, y: m.image.height / 2))!, CGPoint(x: d.midX, y: d.midY), 1), "centre \(d)")
            check(near(m.toGlobal(CGPoint(x: m.image.width, y: m.image.height))!, CGPoint(x: d.maxX - 1, y: d.maxY - 1), 1.5), "bottom-right corner \(d)")
            for g in [CGPoint(x: d.minX + 37, y: d.minY + 911 * d.height / 982), CGPoint(x: d.midX + 101, y: d.minY + 5)] {
                check(near(m.toGlobal(m.toImage(g))!, g, 0.01), "round trip \(g) on \(d)")
            }
            check(m.toGlobal(CGPoint(x: -1, y: 10)) == nil && m.toGlobal(CGPoint(x: 10, y: m.image.height + 1)) == nil, "outside image -> nil \(d)")
        }

        // --- AppKit <-> global flip uses the PRIMARY display height ---
        let ph: CGFloat = 982
        check(Geometry.appKitToGlobal(CGPoint(x: 100, y: 982), primaryHeight: ph) == CGPoint(x: 100, y: 0), "top of primary -> y 0")
        check(Geometry.appKitToGlobal(CGPoint(x: 100, y: 0), primaryHeight: ph) == CGPoint(x: 100, y: 982), "bottom of primary -> y 982")
        // a 1080-tall display placed above the primary: AppKit frame (0,982,1920,1080) -> global (0,-1080,1920,1080)
        check(Geometry.appKitRectToGlobal(CGRect(x: 0, y: 982, width: 1920, height: 1080), primaryHeight: ph)
              == CGRect(x: 0, y: -1080, width: 1920, height: 1080), "display above primary")
        // the old code flipped with NSScreen.main's height; on a 1080-tall secondary that is off by 98pt
        let wrong = CGPoint(x: 50, y: 1080 - 500.0), right = Geometry.appKitToGlobal(CGPoint(x: 50, y: 500), primaryHeight: ph)
        check(abs(wrong.y - right.y) == 98, "flip with the wrong screen height is off by the height difference")
        // overlay window covering a secondary display: global point -> layer point and back
        let win = CGRect(x: 1512, y: -98, width: 1920, height: 1080)    // AppKit frame of a display right of primary
        let g = CGPoint(x: 1600, y: 300)
        let l = Geometry.globalToWindow(g, windowFrame: win, primaryHeight: ph)
        check(near(Geometry.appKitToGlobal(CGPoint(x: l.x + win.minX, y: l.y + win.minY), primaryHeight: ph), g), "overlay layer round trip")
        check(l == CGPoint(x: 88, y: 780), "overlay layer point value (got \(l))")

        // --- clicking elements: only the visible part counts ---
        let viewport = CGRect(x: 0, y: 120, width: 1000, height: 700)    // web content area under the browser toolbar
        check(Geometry.clickPoint(frame: CGRect(x: 100, y: 300, width: 80, height: 30), clip: viewport) == CGPoint(x: 140, y: 315), "visible element -> centre")
        check(Geometry.clickPoint(frame: CGRect(x: 100, y: 100, width: 80, height: 40), clip: viewport) == CGPoint(x: 140, y: 130), "half under the toolbar -> centre of visible part")
        check(Geometry.clickPoint(frame: CGRect(x: 100, y: 20, width: 80, height: 30), clip: viewport) == nil, "scrolled above the viewport -> refuse")
        check(Geometry.clickPoint(frame: CGRect(x: 100, y: 900, width: 80, height: 30), clip: viewport) == nil, "below the viewport -> refuse")
        check(Geometry.clickPoint(frame: CGRect(x: 100, y: 819, width: 80, height: 30), clip: viewport) == nil, "1pt sliver -> refuse")
        return (passed, fails)
    }

    /// Live: AppKit's NSScreen frames and mouse position, converted by our functions, must equal what CoreGraphics
    /// (the space clicks are posted in) reports for the same displays and the same mouse.
    static func live() -> (Int, [String], String) {
        var passed = 0
        var fails: [String] = []
        var info: [String] = []
        guard let primary = NSScreen.screens.first else { return (0, ["no screens"], "") }
        let ph = primary.frame.height
        for s in NSScreen.screens {
            guard let n = s.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else { continue }
            let cg = CGDisplayBounds(CGDirectDisplayID(n.uint32Value))
            let ours = Geometry.appKitRectToGlobal(s.frame, primaryHeight: ph)
            if ours == cg { passed += 1 } else { fails.append("display \(n): AppKit->global \(ours) != CG \(cg)") }
            info.append("display \(n.uint32Value): \(Int(cg.width))x\(Int(cg.height)) pt at (\(Int(cg.minX)),\(Int(cg.minY))), scale \(s.backingScaleFactor)\(s == primary ? ", primary" : "")")
        }
        if let cgMouse = CGEvent(source: nil)?.location {
            let ours = Geometry.appKitToGlobal(NSEvent.mouseLocation, primaryHeight: ph)
            if near(ours, cgMouse, 1) { passed += 1 } else { fails.append("mouse: AppKit->global \(ours) != CG \(cgMouse)") }
            info.append("mouse now at \(Int(cgMouse.x)),\(Int(cgMouse.y)) (both spaces agree: \(near(ours, cgMouse, 1)))")
        }
        let main = CGDisplayBounds(CGMainDisplayID())
        let img = Geometry.imageSize(forPoints: main.size)
        info.append("screenshot sent to the brain: \(Int(img.width))x\(Int(img.height)) px for \(Int(main.width))x\(Int(main.height)) pt (1 px = \(String(format: "%.3f", main.width / img.width)) pt)")
        return (passed, fails, info.joined(separator: "\n"))
    }

    /// Runs both parts, prints a report, returns the exit code.
    static func runAll() -> Int32 {
        let (up, uf) = unit()
        let (lp, lf, info) = live()
        print(info)
        print("unit: \(up) passed, \(uf.count) failed")
        print("live: \(lp) passed, \(lf.count) failed")
        for f in uf + lf { print("FAIL: \(f)") }
        print(uf.isEmpty && lf.isEmpty ? "OK" : "FAIL")
        return uf.isEmpty && lf.isEmpty ? 0 : 1
    }
}
