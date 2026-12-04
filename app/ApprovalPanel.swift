// Floating approval card: when JARVIS needs the user's OK, a small panel appears on top of whatever he is doing,
// so he never has to switch back to the JARVIS window. Clicking a button does not steal focus from his app.
import AppKit

final class ApprovalPanel {
    static let shared = ApprovalPanel()
    private var panel: NSPanel?
    private var shownId: String?
    private var resolveHandler: ((String, Bool) -> Void)?
    private let titleLabel = NSTextField(labelWithString: "ONAYIN GEREKİYOR")
    private let bodyLabel = NSTextField(wrappingLabelWithString: "")
    private let approve = NSButton(title: "Onayla", target: nil, action: nil)
    private let deny = NSButton(title: "Reddet", target: nil, action: nil)

    /// Show the first pending approval (or hide the card when there is none).
    func show(_ items: [[String: String]], resolve: @escaping (String, Bool) -> Void) {
        resolveHandler = resolve
        guard let first = items.first, let id = first["id"] else { hide(); return }
        if shownId == id, panel?.isVisible == true { return }
        shownId = id
        build()
        bodyLabel.stringValue = ApprovalPanel.humanize(first["text"] ?? "")
        guard let p = panel, let screen = NSScreen.main else { return }
        let size = NSSize(width: 460, height: 140)
        let visible = screen.visibleFrame
        let end = NSRect(x: visible.midX - size.width / 2, y: visible.maxY - size.height - 14, width: size.width, height: size.height)
        p.setFrame(end.offsetBy(dx: 0, dy: 40), display: false)
        p.alphaValue = 0
        p.orderFrontRegardless()
        NSAnimationContext.runAnimationGroup { ctx in
            ctx.duration = 0.28
            ctx.timingFunction = CAMediaTimingFunction(name: .easeOut)
            p.animator().setFrame(end, display: true)
            p.animator().alphaValue = 1
        }
    }

    func hide() {
        shownId = nil
        guard let p = panel, p.isVisible else { return }
        NSAnimationContext.runAnimationGroup({ ctx in
            ctx.duration = 0.2
            p.animator().alphaValue = 0
        }, completionHandler: { p.orderOut(nil) })
    }

    /// The gateway's description is technical; keep the part Kullanıcı cares about.
    private static func humanize(_ text: String) -> String {
        var t = text
        if let r = t.range(of: ": ") , t.hasPrefix("plugin:") { t = String(t[r.upperBound...]) }
        t = t.replacingOccurrences(of: "This action can affect things outside JARVIS's memory (messages, system, network). Parameters:", with: "Ayrıntı:")
        return String(t.prefix(240))
    }

    private func build() {
        if panel != nil { return }
        let p = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 460, height: 140),
                        styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        p.level = .statusBar
        p.isOpaque = false
        p.backgroundColor = .clear
        p.hasShadow = true
        p.hidesOnDeactivate = false
        p.becomesKeyOnlyIfNeeded = true
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        // Same look as the desk app (hud/index.html): graphite card, amber = "needs your OK", one cyan hairline on top.
        let amber = NSColor(red: 0.95, green: 0.66, blue: 0.23, alpha: 1)
        let box = NSView(frame: p.contentRect(forFrameRect: p.frame))
        box.wantsLayer = true
        box.layer?.backgroundColor = NSColor(red: 0.063, green: 0.082, blue: 0.11, alpha: 0.97).cgColor
        box.layer?.cornerRadius = 14
        box.layer?.borderWidth = 1
        box.layer?.borderColor = amber.withAlphaComponent(0.45).cgColor
        let hair = CAGradientLayer()
        hair.frame = CGRect(x: 24, y: box.bounds.height - 1, width: box.bounds.width - 48, height: 1)
        hair.startPoint = CGPoint(x: 0, y: 0.5); hair.endPoint = CGPoint(x: 1, y: 0.5)
        let cyan = NSColor(red: 0.345, green: 0.769, blue: 0.941, alpha: 1)
        hair.colors = [cyan.withAlphaComponent(0).cgColor, cyan.withAlphaComponent(0.7).cgColor, cyan.withAlphaComponent(0).cgColor]
        box.layer?.addSublayer(hair)
        titleLabel.stringValue = "JARVIS · Onayınız gerekiyor"
        titleLabel.font = .systemFont(ofSize: 12.5, weight: .semibold)
        titleLabel.textColor = amber
        bodyLabel.font = .systemFont(ofSize: 14)
        bodyLabel.textColor = NSColor(red: 0.906, green: 0.929, blue: 0.953, alpha: 1)
        bodyLabel.maximumNumberOfLines = 3
        bodyLabel.lineBreakMode = .byTruncatingTail
        for (b, key) in [(approve, "\r"), (deny, "")] {
            b.bezelStyle = .rounded
            b.controlSize = .large
            b.keyEquivalent = key
            b.target = self
        }
        approve.action = #selector(onApprove)
        deny.action = #selector(onDeny)
        approve.bezelColor = NSColor(red: 0.25, green: 0.81, blue: 0.56, alpha: 1)
        let buttons = NSStackView(views: [approve, deny])
        buttons.spacing = 10
        let stack = NSStackView(views: [titleLabel, bodyLabel, buttons])
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 8
        stack.translatesAutoresizingMaskIntoConstraints = false
        box.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: box.leadingAnchor, constant: 18),
            stack.trailingAnchor.constraint(equalTo: box.trailingAnchor, constant: -18),
            stack.topAnchor.constraint(equalTo: box.topAnchor, constant: 14),
            stack.bottomAnchor.constraint(lessThanOrEqualTo: box.bottomAnchor, constant: -12),
        ])
        p.contentView = box
        panel = p
    }

    @objc private func onApprove() { answer(true) }
    @objc private func onDeny() { answer(false) }

    private func answer(_ allow: Bool) {
        guard let id = shownId else { return }
        hide()
        resolveHandler?(id, allow)
    }
}
