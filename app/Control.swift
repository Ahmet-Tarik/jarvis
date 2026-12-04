// JARVIS screen control: JARVIS's own visible cursor + a small set of UI actions, only inside a session Kullanıcı approved.
//
// Requests arrive as files from the jarvis-core plugin (tool `jarvis_screen`):
//   ~/.local/state/jarvis/control/req-<id>.json  {id, action, ...}   ->   res-<id>.json  {ok, text}
// Safety built into the app (not into the model):
//   * nothing acts unless a session is open (opened by action "begin", which the plugin gates behind the user's approval);
//   * a session ends after 5 minutes, on "end", or the moment Kullanıcı presses Esc;
//   * never types into a password field; refuses to act in System Settings, Terminal, password managers, Keychain;
//   * every move is shown: the cursor flies in from above the screen, travels to the target, then acts.
// Needs the macOS Accessibility permission for JARVIS.app (Kullanıcı grants it himself in System Settings).
import AppKit
import ApplicationServices

final class Control {
    static let shared = Control()
    private let dir = URL(fileURLWithPath: NSHomeDirectory() + "/.local/state/jarvis/control")
    private var timer: Timer?
    private var sessionEnds: Date?
    private var goal = ""
    /// Elements from the last look. The frame is re-read live at click time (a page may have scrolled since), and
    /// `clips` are the window/scroll areas around it, so only the part actually visible gets clicked.
    private var elements: [(el: AXUIElement, clips: [AXUIElement], label: String, secure: Bool)] = []
    /// How the last screenshot's pixels map to screen points (x,y clicks are given in those pixels).
    private var shot: (map: ShotMap, at: Date)?
    private var extra: [String: Any] = [:]
    private var overlay: NSWindow?
    private let cursor = CALayer()
    private let hud = CALayer()
    private let edge = CALayer()
    private let ring = CAShapeLayer()
    private let dot = CALayer()
    private var titleText = CATextLayer()
    private var goalText = CATextLayer()
    private var stepText = CATextLayer()
    private var escText = CATextLayer()
    private var escMonitor: Any?
    private let blockedApps: Set<String> = [
        "com.apple.systempreferences", "com.apple.Terminal", "com.googlecode.iterm2", "dev.warp.Warp-Stable",
        "com.apple.keychainaccess", "com.apple.Passwords", "com.1password.1password", "com.agilebits.onepassword7",
        "com.bitwarden.desktop",
    ]
    private let wanted: Set<String> = [
        "AXButton", "AXLink", "AXTextField", "AXTextArea", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXMenuItem",
        "AXMenuButton", "AXTab", "AXComboBox", "AXSearchField", "AXSecureTextField", "AXStaticText", "AXHeading",
    ]

    var active: Bool { if let e = sessionEnds, e > Date() { return true }; return false }

    func start() {
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        timer = Timer.scheduledTimer(withTimeInterval: 0.15, repeats: true) { [weak self] _ in self?.poll() }
    }

    // MARK: request loop

    private func poll() {
        if sessionEnds != nil, !active { finish(reason: "süre doldu") }
        guard let files = try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil) else { return }
        for f in files where f.lastPathComponent.hasPrefix("req-") && f.pathExtension == "json" {
            guard let data = try? Data(contentsOf: f), let req = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let id = req["id"] as? String, id.range(of: "^[A-Za-z0-9-]{8,64}$", options: .regularExpression) != nil else {
                try? FileManager.default.removeItem(at: f); continue
            }
            try? FileManager.default.removeItem(at: f)
            extra = [:]
            let (ok, text) = handle(req)
            var body: [String: Any] = ["ok": ok, "text": text]
            body.merge(extra) { a, _ in a }
            let res = try? JSONSerialization.data(withJSONObject: body)
            try? res?.write(to: dir.appendingPathComponent("res-\(id).json"), options: .atomic)
        }
    }

    private func handle(_ r: [String: Any]) -> (Bool, String) {
        let action = r["action"] as? String ?? ""
        if action == "status" {
            return (true, "accessibility_permission=\(AXIsProcessTrusted()) session_active=\(active)")
        }
        if action == "screenshot" {      // one still image of the main display, for the brain to look at
            let raw = dir.appendingPathComponent("screen-raw.png").path, out = dir.appendingPathComponent("screen.jpg").path
            for f in [raw, out] { try? FileManager.default.removeItem(atPath: f) }
            let display = CGDisplayBounds(CGMainDisplayID())          // global points; screencapture -m = this display
            let (_, code) = run(["/usr/sbin/screencapture", "-x", "-m", "-t", "png", raw])
            guard code == 0, FileManager.default.fileExists(atPath: raw) else {
                return (false, "Could not capture the screen. JARVIS.app probably lacks the Screen Recording permission: System Settings > Privacy & Security > Screen & System Audio Recording > JARVIS. Tell Kullanıcı, then stop.")
            }
            // Exactly this size, so no API shrinks it again and every pixel maps back to a known screen point.
            let want = Geometry.imageSize(forPoints: display.size)
            _ = run(["/usr/bin/sips", "-z", "\(Int(want.height))", "\(Int(want.width))", "-s", "format", "jpeg", "-s", "formatOptions", "75", raw, "--out", out])
            try? FileManager.default.removeItem(atPath: raw)
            guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: out) as CFURL, nil),
                  let props = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [CFString: Any],
                  let w = props[kCGImagePropertyPixelWidth] as? Int, let h = props[kCGImagePropertyPixelHeight] as? Int else {
                return (false, "Could not prepare the screenshot.")
            }
            shot = (ShotMap(display: display, image: CGSize(width: w, height: h)), Date())
            extra = ["width": w, "height": h]
            flashLook()
            return (true, out)
        }
        guard AXIsProcessTrusted() else {
            let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
            _ = AXIsProcessTrustedWithOptions(opts)   // shows the system dialog that sends Kullanıcı to Settings
            return (false, "JARVIS.app has no Accessibility permission yet. Kullanıcı must enable it: System Settings > Privacy & Security > Accessibility > JARVIS. Tell him, then stop.")
        }
        if action == "begin" {
            goal = String((r["goal"] as? String ?? "").prefix(120))
            let alert = NSAlert()
            alert.messageText = "JARVIS ekran kontrolü istiyor"
            alert.informativeText = goal.isEmpty
                ? "5 dakikalık ekran kontrolü oturumu açılsın mı? Esc ile istediğiniz an durdurabilirsiniz."
                : "Amaç: \(goal)\n\n5 dakikalık oturum açılsın mı? Esc ile istediğiniz an durdurabilirsiniz."
            alert.alertStyle = .warning
            alert.addButton(withTitle: "Onayla")
            alert.addButton(withTitle: "Reddet")
            NSApp.activate(ignoringOtherApps: true)
            guard alert.runModal() == .alertFirstButtonReturn else {
                return (false, "Kullanıcı ekran kontrolü oturumunu reddetti.")
            }
            sessionEnds = Date().addingTimeInterval(300)
            showOverlay()
            return (true, "Control session open for 5 minutes. Kullanıcı sees your cursor and can stop you with Esc. Call look next.")
        }
        guard active else { return (false, "No control session is open (never started, timed out, or Kullanıcı pressed Esc). Ask him before starting again.") }
        if action == "end" { finish(reason: "bitti"); return (true, "Session closed.") }
        if let app = NSWorkspace.shared.frontmostApplication, let b = app.bundleIdentifier, blockedApps.contains(b) {
            return (false, "Refused: \(app.localizedName ?? b) is off limits for screen control.")
        }
        switch action {
        case "look": setStep("Ekrana bakıyorum…"); return (true, look())
        case "click", "double_click":
            let (point, why) = target(r)
            guard let p = point else { return (false, why) }
            setStep("Tıklıyorum: \(targetLabel(r))")
            moveCursor(to: p)
            ripple(at: p)
            click(p, double: action == "double_click")
            return (true, "Clicked at \(Int(p.x)),\(Int(p.y)). Call look to see the result.")
        case "type":
            guard let text = r["text"] as? String, !text.isEmpty else { return (false, "Give text.") }
            if focusedIsSecure() { return (false, "Refused: the focused field is a password field. Kullanıcı types passwords himself.") }
            setStep("Yazıyorum: \(String(text.prefix(48)))")
            type(String(text.prefix(2000)))
            return (true, "Typed \(min(text.count, 2000)) characters.")
        case "key":
            guard let combo = r["keys"] as? String, press(combo) else { return (false, "Unknown key. Use e.g. return, tab, escape, space, delete, up, down, left, right, cmd+l, cmd+a, cmd+w, cmd+t.") }
            setStep("Tuş: \(combo)")
            return (true, "Pressed \(combo).")
        case "scroll":
            let dy = Int32(max(-30, min(30, (r["amount"] as? Int) ?? -8)))
            CGEvent(scrollWheelEvent2Source: nil, units: .line, wheelCount: 1, wheel1: dy, wheel2: 0, wheel3: 0)?.post(tap: .cghidEventTap)
            setStep(dy < 0 ? "Aşağı kaydırıyorum" : "Yukarı kaydırıyorum")
            return (true, "Scrolled \(dy) lines.")
        default: return (false, "Unknown action.")
        }
    }

    // MARK: session visuals (HUD pill at the top + JARVIS cursor)

    private func label(_ size: CGFloat, _ color: NSColor, mono: Bool = false, weight: NSFont.Weight = .regular) -> CATextLayer {
        let t = CATextLayer()
        t.font = mono ? NSFont.monospacedSystemFont(ofSize: size, weight: weight) : NSFont.systemFont(ofSize: size, weight: weight)
        t.fontSize = size
        t.foregroundColor = color.cgColor
        t.contentsScale = NSScreen.main?.backingScaleFactor ?? 2
        t.truncationMode = .end          // long goals end with "…" instead of spilling out
        t.isWrapped = false
        return t
    }

    private func buildOverlay(_ screen: NSScreen) {
        let w = NSWindow(contentRect: screen.frame, styleMask: .borderless, backing: .buffered, defer: false)
        w.isOpaque = false; w.backgroundColor = .clear; w.ignoresMouseEvents = true; w.hasShadow = false
        w.level = .screenSaver; w.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle]
        let v = NSView(frame: screen.frame); v.wantsLayer = true; w.contentView = v
        let cyan = NSColor(red: 0.345, green: 0.769, blue: 0.941, alpha: 1)

        // screen-edge glow: the whole display reads as "JARVIS is driving"
        edge.borderColor = cyan.withAlphaComponent(0.55).cgColor; edge.borderWidth = 2
        edge.shadowColor = cyan.cgColor; edge.shadowRadius = 18; edge.shadowOpacity = 0.8; edge.shadowOffset = .zero
        edge.cornerRadius = 12

        hud.backgroundColor = NSColor(red: 0.063, green: 0.082, blue: 0.11, alpha: 0.95).cgColor
        hud.cornerRadius = 16; hud.borderWidth = 1; hud.borderColor = cyan.withAlphaComponent(0.45).cgColor
        hud.shadowColor = cyan.cgColor; hud.shadowRadius = 14; hud.shadowOpacity = 0.3; hud.shadowOffset = .zero

        ring.fillColor = nil; ring.strokeColor = cyan.cgColor; ring.lineWidth = 2.5; ring.lineCap = .round
        ring.strokeStart = 0; ring.strokeEnd = 0.7
        dot.backgroundColor = cyan.cgColor; dot.cornerRadius = 5
        dot.shadowColor = cyan.cgColor; dot.shadowRadius = 8; dot.shadowOpacity = 1; dot.shadowOffset = .zero

        titleText = label(11, cyan, mono: true, weight: .semibold)
        goalText = label(15, NSColor(red: 0.906, green: 0.929, blue: 0.953, alpha: 1), weight: .semibold)
        stepText = label(12.5, NSColor(red: 0.576, green: 0.631, blue: 0.69, alpha: 1))
        escText = label(10.5, NSColor(white: 0.85, alpha: 1), mono: true, weight: .medium)
        escText.alignmentMode = .center
        escText.backgroundColor = NSColor(white: 1, alpha: 0.09).cgColor
        escText.cornerRadius = 7; escText.borderWidth = 1; escText.borderColor = NSColor(white: 1, alpha: 0.22).cgColor
        for l in [ring, dot, titleText, goalText, stepText, escText] as [CALayer] { hud.addSublayer(l) }

        cursor.bounds = CGRect(x: 0, y: 0, width: 34, height: 34)
        cursor.contents = Control.cursorImage()
        cursor.anchorPoint = CGPoint(x: 0.12, y: 0.88)   // tip of the arrow
        cursor.shadowColor = cyan.cgColor; cursor.shadowRadius = 12; cursor.shadowOpacity = 0.9; cursor.shadowOffset = .zero
        v.layer?.addSublayer(edge); v.layer?.addSublayer(hud); v.layer?.addSublayer(cursor)
        overlay = w
    }

    private func layoutHUD(_ size: CGSize) {
        let width = min(640, size.width - 120), height: CGFloat = 76
        CATransaction.begin(); CATransaction.setDisableActions(true)
        edge.frame = CGRect(origin: .zero, size: size).insetBy(dx: 3, dy: 3)
        hud.frame = CGRect(x: (size.width - width) / 2, y: size.height - height - 46, width: width, height: height)
        ring.frame = CGRect(x: 18, y: 20, width: 36, height: 36)
        ring.path = CGPath(ellipseIn: CGRect(x: 2, y: 2, width: 32, height: 32), transform: nil)
        dot.frame = CGRect(x: 31, y: 33, width: 10, height: 10)
        let textX: CGFloat = 70, textW = width - textX - 86
        titleText.frame = CGRect(x: textX, y: 52, width: textW, height: 14)
        goalText.frame = CGRect(x: textX, y: 30, width: textW, height: 19)
        stepText.frame = CGRect(x: textX, y: 11, width: textW, height: 16)
        escText.frame = CGRect(x: width - 74, y: 28, width: 56, height: 19)
        CATransaction.commit()
    }

    private func setStep(_ text: String) {
        CATransaction.begin(); CATransaction.setDisableActions(true)
        stepText.string = text
        CATransaction.commit()
    }

    private func showOverlay() {
        guard let screen = NSScreen.screens.first else { return }
        if overlay == nil { buildOverlay(screen) }
        overlay?.setFrame(screen.frame, display: true)
        let size = screen.frame.size
        layoutHUD(size)
        CATransaction.begin(); CATransaction.setDisableActions(true)
        titleText.string = "JARVIS · EKRAN KONTROLÜ"
        goalText.string = goal.isEmpty ? "Ekranı kullanıyorum" : goal
        stepText.string = "Başlıyorum…"
        escText.string = "Esc: dur"
        cursor.position = CGPoint(x: size.width / 2, y: size.height + 80)    // above the top edge: it flies in from outside
        CATransaction.commit()
        overlay?.orderFrontRegardless()

        // entrance: the pill drops in, the edge glow fades up, the ring spins while the session lasts
        let drop = CABasicAnimation(keyPath: "position.y")
        drop.fromValue = hud.position.y + 120; drop.toValue = hud.position.y; drop.duration = 0.5
        drop.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.9, 0.2, 1)
        hud.add(drop, forKey: "drop")
        for l in [hud, edge] {
            let fade = CABasicAnimation(keyPath: "opacity"); fade.fromValue = 0; fade.toValue = 1; fade.duration = 0.45
            l.opacity = 1; l.add(fade, forKey: "fade")
        }
        let spin = CABasicAnimation(keyPath: "transform.rotation.z")
        spin.fromValue = 0; spin.toValue = -2 * Double.pi; spin.duration = 1.6; spin.repeatCount = .infinity
        ring.add(spin, forKey: "spin")
        let breathe = CABasicAnimation(keyPath: "opacity")
        breathe.fromValue = 1; breathe.toValue = 0.35; breathe.duration = 1.1; breathe.autoreverses = true; breathe.repeatCount = .infinity
        dot.add(breathe, forKey: "breathe"); edge.add(breathe, forKey: "breathe")
        animateCursor(to: CGPoint(x: size.width / 2, y: size.height * 0.62), duration: 0.9)

        if escMonitor == nil {
            escMonitor = NSEvent.addGlobalMonitorForEvents(matching: .keyDown) { [weak self] e in
                if e.keyCode == 53 { DispatchQueue.main.async { self?.finish(reason: "Esc ile durdurdun") } }
            }
        }
    }

    private func finish(reason: String) {
        sessionEnds = nil
        elements = []
        if let m = escMonitor { NSEvent.removeMonitor(m); escMonitor = nil }
        guard let w = overlay, let screen = NSScreen.screens.first else { return }
        CATransaction.begin(); CATransaction.setDisableActions(true)
        titleText.string = "JARVIS · KONTROLÜ BIRAKTIM"
        stepText.string = reason
        CATransaction.commit()
        ring.removeAnimation(forKey: "spin"); edge.removeAnimation(forKey: "breathe")
        animateCursor(to: CGPoint(x: cursor.position.x, y: screen.frame.height + 80), duration: 0.6)
        for l in [hud, edge] {
            let fade = CABasicAnimation(keyPath: "opacity"); fade.fromValue = 1; fade.toValue = 0
            fade.beginTime = CACurrentMediaTime() + 0.7; fade.duration = 0.5; fade.fillMode = .both
            l.opacity = 0; l.add(fade, forKey: "fade")
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.4) { if !self.active { w.orderOut(nil) } }
    }

    /// A brief glow around the screen whenever JARVIS takes a look, so a screenshot is never silent.
    private func flashLook() {
        guard let screen = NSScreen.screens.first else { return }
        if overlay == nil { buildOverlay(screen) }
        overlay?.setFrame(screen.frame, display: true)
        layoutHUD(screen.frame.size)
        if !active { hud.opacity = 0 }
        overlay?.orderFrontRegardless()
        let flash = CAKeyframeAnimation(keyPath: "opacity")
        flash.values = [0, 1, 1, 0]; flash.keyTimes = [0, 0.15, 0.6, 1]; flash.duration = 1.1
        edge.opacity = active ? 1 : 0
        edge.add(flash, forKey: "look")
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.3) { if !self.active { self.overlay?.orderOut(nil) } }
    }

    private func animateCursor(to p: CGPoint, duration: CFTimeInterval) {
        let a = CABasicAnimation(keyPath: "position")
        a.fromValue = cursor.presentation()?.position ?? cursor.position
        a.toValue = p; a.duration = duration
        a.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        cursor.position = p
        cursor.add(a, forKey: "move")
    }

    /// Fly the JARVIS cursor to a point given in global top-left coordinates, and wait until it gets there.
    private func moveCursor(to p: CGPoint) {
        animateCursor(to: layerPoint(p), duration: 0.45)
        RunLoop.current.run(until: Date().addingTimeInterval(0.5))
    }

    /// A global top-left point as a position in the overlay's layer (bottom-left of the overlay window = 0,0).
    private func layerPoint(_ p: CGPoint) -> CGPoint {
        let primaryHeight = NSScreen.screens.first?.frame.height ?? 0
        return Geometry.globalToWindow(p, windowFrame: overlay?.frame ?? .zero, primaryHeight: primaryHeight)
    }

    /// Expanding ring where a click lands, so the eye catches it.
    private func ripple(at p: CGPoint) {
        guard let root = overlay?.contentView?.layer else { return }
        let r = CAShapeLayer()
        r.path = CGPath(ellipseIn: CGRect(x: -14, y: -14, width: 28, height: 28), transform: nil)
        r.position = layerPoint(p)
        r.fillColor = nil; r.strokeColor = NSColor(red: 0.345, green: 0.769, blue: 0.941, alpha: 1).cgColor; r.lineWidth = 2.5
        root.insertSublayer(r, below: cursor)
        let grow = CABasicAnimation(keyPath: "transform.scale"); grow.fromValue = 0.3; grow.toValue = 2.6
        let fade = CABasicAnimation(keyPath: "opacity"); fade.fromValue = 1; fade.toValue = 0
        let g = CAAnimationGroup(); g.animations = [grow, fade]; g.duration = 0.55
        r.opacity = 0; r.add(g, forKey: "ripple")
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.7) { r.removeFromSuperlayer() }
    }

    private static func cursorImage() -> CGImage? {
        let img = NSImage(size: NSSize(width: 34, height: 34))
        img.lockFocus()
        let path = NSBezierPath()
        path.move(to: NSPoint(x: 4, y: 30)); path.line(to: NSPoint(x: 4, y: 6)); path.line(to: NSPoint(x: 11, y: 12))
        path.line(to: NSPoint(x: 16, y: 2)); path.line(to: NSPoint(x: 20, y: 4)); path.line(to: NSPoint(x: 15, y: 14))
        path.line(to: NSPoint(x: 24, y: 14)); path.close()
        NSColor(red: 0.345, green: 0.769, blue: 0.941, alpha: 1).setFill(); path.fill()
        NSColor.white.setStroke(); path.lineWidth = 1.5; path.stroke()
        img.unlockFocus()
        return img.cgImage(forProposedRect: nil, context: nil, hints: nil)
    }

    // MARK: seeing (Accessibility tree of the frontmost window, no screenshots)

    private func attr(_ e: AXUIElement, _ name: String) -> AnyObject? {
        var v: AnyObject?
        return AXUIElementCopyAttributeValue(e, name as CFString, &v) == .success ? v : nil
    }

    private func frame(_ e: AXUIElement) -> CGRect? {
        guard let p = attr(e, kAXPositionAttribute), let s = attr(e, kAXSizeAttribute) else { return nil }
        var point = CGPoint.zero, size = CGSize.zero
        AXValueGetValue(p as! AXValue, .cgPoint, &point); AXValueGetValue(s as! AXValue, .cgSize, &size)
        return CGRect(origin: point, size: size)
    }

    private func look() -> String {
        guard let app = NSWorkspace.shared.frontmostApplication else { return "No frontmost app." }
        let root = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetAttributeValue(root, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)   // makes browsers expose page content
        AXUIElementSetAttributeValue(root, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        guard let win = attr(root, kAXFocusedWindowAttribute) ?? (attr(root, kAXWindowsAttribute) as? [AXUIElement])?.first as AnyObject? else {
            return "App: \(app.localizedName ?? "?"). It has no window."
        }
        elements = []
        var lines: [String] = []
        var visited = 0
        let winEl = win as! AXUIElement
        // clip = what is really on screen: displays ∩ window ∩ every scroll/web area on the way down. Elements
        // scrolled out of a page still report frames (above the viewport, under the toolbar, or below the window);
        // listing and clicking those is what sent clicks too high or too low.
        let clip0 = Control.displaysUnion().intersection(frame(winEl) ?? Control.displaysUnion())
        func walk(_ e: AXUIElement, _ depth: Int, _ clip: CGRect, _ clips: [AXUIElement]) {
            if depth > 28 || visited > 6000 || elements.count >= 140 { return }
            visited += 1
            let role = attr(e, kAXRoleAttribute) as? String ?? ""
            var clip = clip, clips = clips
            if Control.clipRoles.contains(role), let f = frame(e) { clip = clip.intersection(f); clips.append(e) }
            if clip.isNull || clip.width < 2 || clip.height < 2 { return }      // nothing below this is visible
            if wanted.contains(role), let f = frame(e), f.width > 3, f.height > 3, Geometry.clickPoint(frame: f, clip: clip) != nil {
                let parts = [attr(e, kAXTitleAttribute) as? String, attr(e, kAXDescriptionAttribute) as? String,
                             role == "AXSecureTextField" ? nil : attr(e, kAXValueAttribute) as? String,
                             attr(e, kAXPlaceholderValueAttribute) as? String]
                let label = parts.compactMap { $0?.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
                    .reduce(into: [String]()) { if !$0.contains($1) { $0.append($1) } }.joined(separator: " · ")
                let text = String(label.prefix(90)).replacingOccurrences(of: "\n", with: " ")
                let isText = role == "AXStaticText" || role == "AXHeading"
                if !(isText && text.isEmpty) && !(isText && text.count < 2) {
                    elements.append((e, [winEl] + clips, text, role == "AXSecureTextField"))
                    let kind = role.replacingOccurrences(of: "AX", with: "").lowercased()
                    lines.append(isText ? "   \(kind): \(text)" : "#\(elements.count) \(kind) \"\(text)\"")
                    if isText { elements.removeLast() }
                }
            }
            for c in (attr(e, kAXChildrenAttribute) as? [AXUIElement]) ?? [] { walk(c, depth + 1, clip, clips) }
        }
        walk(winEl, 0, clip0, [])
        let title = attr(winEl, kAXTitleAttribute) as? String ?? ""
        return "App: \(app.localizedName ?? "?") | Window: \(title)\nNumbered lines can be clicked with element=<number>; indented lines are text on the page.\n"
            + lines.prefix(220).joined(separator: "\n") + (elements.count >= 140 ? "\n(more below: scroll, then look again)" : "")
    }

    /// Roles whose frame bounds what is visible of their children.
    private static let clipRoles: Set<String> = ["AXScrollArea", "AXWebArea", "AXWindow"]

    /// All displays together, in global top-left points.
    private static func displaysUnion() -> CGRect {
        var ids = [CGDirectDisplayID](repeating: 0, count: 16), n: UInt32 = 0
        CGGetActiveDisplayList(16, &ids, &n)
        return ids.prefix(Int(n)).map { CGDisplayBounds($0) }.reduce(CGRect.null) { $0.union($1) }
    }

    /// The global point to click, or why not. element: re-read its frame now and click the centre of its visible
    /// part. x,y: pixels of the LAST screenshot (what the brain looked at), mapped back to screen points.
    private func target(_ r: [String: Any]) -> (CGPoint?, String) {
        if let n = r["element"] as? Int {
            guard n >= 1, n <= elements.count else { return (nil, "No element #\(n) in the last look. Call look again.") }
            let item = elements[n - 1]
            guard let f = frame(item.el) else { return (nil, "Element #\(n) is gone (the page changed). Call look again.") }
            var clip = Control.displaysUnion()
            for c in item.clips { if let cf = frame(c) { clip = clip.intersection(cf) } }
            guard let p = Geometry.clickPoint(frame: f, clip: clip) else {
                return (nil, "Element #\(n) is not visible now (scrolled away or covered). Call look again, scroll if needed.")
            }
            return (p, "")
        }
        let x = (r["x"] as? Double) ?? (r["x"] as? Int).map(Double.init), y = (r["y"] as? Double) ?? (r["y"] as? Int).map(Double.init)
        guard let x, let y else { return (nil, "Give element (number from the last look) or x and y (pixels in the last screenshot).") }
        guard let s = shot, Date().timeIntervalSince(s.at) < 600, s.map.display == CGDisplayBounds(CGMainDisplayID()) else {
            return (nil, "x,y are pixels of a screenshot: take action=screenshot first (or click by element from look).")
        }
        guard let p = s.map.toGlobal(CGPoint(x: x, y: y)) else {
            return (nil, "x,y outside the last screenshot (\(Int(s.map.image.width))x\(Int(s.map.image.height)) px).")
        }
        return (p, "")
    }

    private func targetLabel(_ r: [String: Any]) -> String {
        if let n = r["element"] as? Int, n >= 1, n <= elements.count, !elements[n - 1].label.isEmpty { return String(elements[n - 1].label.prefix(48)) }
        return "ekrandaki nokta"
    }

    private func focusedIsSecure() -> Bool {
        let sys = AXUIElementCreateSystemWide()
        guard let f = attr(sys, kAXFocusedUIElementAttribute) else { return false }
        let role = attr(f as! AXUIElement, kAXRoleAttribute) as? String ?? ""
        let sub = attr(f as! AXUIElement, kAXSubroleAttribute) as? String ?? ""
        return role == "AXSecureTextField" || sub == "AXSecureTextField"
    }

    // MARK: acting (synthetic input)

    private func click(_ p: CGPoint, double: Bool) {
        // move there first: web pages and many apps only accept a click where the pointer already is (hover state)
        CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: p, mouseButton: .left)?.post(tap: .cghidEventTap)
        usleep(60_000)
        for i in 1...(double ? 2 : 1) {
            for type in [CGEventType.leftMouseDown, .leftMouseUp] {
                let e = CGEvent(mouseEventSource: nil, mouseType: type, mouseCursorPosition: p, mouseButton: .left)
                e?.setIntegerValueField(.mouseEventClickState, value: Int64(i))
                e?.post(tap: .cghidEventTap)
                usleep(40_000)
            }
        }
    }

    private func type(_ text: String) {
        for scalar in text.unicodeScalars {
            var chars = Array(String(scalar).utf16)
            for down in [true, false] {
                let e = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: down)
                e?.keyboardSetUnicodeString(stringLength: chars.count, unicodeString: &chars)
                e?.post(tap: .cghidEventTap)
            }
            usleep(12_000)
        }
    }

    private func press(_ combo: String) -> Bool {
        let codes: [String: CGKeyCode] = ["return": 36, "enter": 36, "tab": 48, "space": 49, "delete": 51, "backspace": 51, "escape": 53,
                                          "left": 123, "right": 124, "down": 125, "up": 126, "pagedown": 121, "pageup": 116,
                                          "a": 0, "c": 8, "f": 3, "l": 37, "r": 15, "t": 17, "v": 9, "w": 13, "x": 7, "z": 6]
        let parts = combo.lowercased().split(separator: "+").map(String.init)
        guard let key = parts.last, let code = codes[key] else { return false }
        var flags: CGEventFlags = []
        for m in parts.dropLast() {
            switch m {
            case "cmd", "command": flags.insert(.maskCommand)
            case "shift": flags.insert(.maskShift)
            case "alt", "option": flags.insert(.maskAlternate)
            case "ctrl", "control": flags.insert(.maskControl)
            default: return false
            }
        }
        for down in [true, false] {
            let e = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down)
            e?.flags = flags
            e?.post(tap: .cghidEventTap)
            usleep(30_000)
        }
        return true
    }
}
