// JARVIS desk app: a menu bar icon + window showing hud/index.html (chat, status, mail headers).
// The page talks to this app through one script bridge ("jarvis"):
//   {type:"ready"|"state"}      -> app pushes hud/state.json into window.jarvisState(...)
//   {type:"send", text:"..."}   -> app runs `openclaw agent` (same brain, tools and memory as Telegram, its own
//                                  conversation thread) and answers through window.jarvisReply(text, ok)
// Nothing else is exposed to the page; it cannot run commands or read files.
import AppKit
import WebKit

let root = Bundle.main.url(forResource: "source-root", withExtension: "txt")
    .flatMap { try? String(contentsOf: $0, encoding: .utf8) }
    ?? FileManager.default.currentDirectoryPath
let hudURL = URL(fileURLWithPath: root + "/hud/index.html")
let stateURL = URL(fileURLWithPath: root + "/hud/state.json")
let openclaw = ProcessInfo.processInfo.environment["JARVIS_OPENCLAW"] ?? "/opt/homebrew/bin/openclaw"
let telegramBot: String? = {
    let raw = (ProcessInfo.processInfo.environment["JARVIS_TELEGRAM_BOT"] ?? "")
        .trimmingCharacters(in: .whitespacesAndNewlines)
        .trimmingCharacters(in: CharacterSet(charactersIn: "@"))
    return raw.range(of: "^[A-Za-z0-9_]{3,64}$", options: .regularExpression) != nil ? raw : nil
}()
let sessionId = "jarvis-desk"

/// Runs a local command and returns (stdout, exit code). Blocking.
func run(_ argv: [String]) -> (String, Int32) {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: argv[0])
    p.arguments = Array(argv.dropFirst())
    var env = ProcessInfo.processInfo.environment
    env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    p.environment = env
    p.currentDirectoryURL = URL(fileURLWithPath: NSHomeDirectory())
    let out = Pipe()
    p.standardOutput = out
    p.standardError = Pipe()
    do { try p.run() } catch { return ("", -1) }
    let data = out.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    return (String(data: data, encoding: .utf8) ?? "", p.terminationStatus)
}

/// JARVIS's voice on this Mac: voice/speak.sh (local Piper) → WAV → speakers. Nothing leaves the machine.
enum Voice {
    private static var sound: NSSound?
    private static var generation = 0
    static var enabled: Bool { UserDefaults.standard.object(forKey: "voice") as? Bool ?? true }

    static func stop() { generation += 1; sound?.stop(); sound = nil }

    static func say(_ text: String) {
        guard enabled else { return }
        stop()
        let mine = generation
        let spoken = String(text.prefix(900))
        DispatchQueue.global(qos: .userInitiated).async {
            let wav = NSTemporaryDirectory() + "jarvis-say-\(UUID().uuidString).wav"
            let (_, code) = run([root + "/voice/speak.sh", wav, spoken])
            DispatchQueue.main.async {
                defer { try? FileManager.default.removeItem(atPath: wav) }
                guard code == 0, mine == generation, let s = NSSound(contentsOfFile: wav, byReference: false) else { return }
                sound = s
                s.play()
            }
        }
    }
}

final class Bridge: NSObject, WKScriptMessageHandler {
    weak var web: WKWebView?
    private var busy = false

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
        switch type {
        case "ready": pushState(); pushVoice(); pushApprovals()
        case "state": pushState()
        case "send":
            if let text = body["text"] as? String { send(String(text.prefix(4000))) }
        case "voice":   // {type:"voice", on:true|false} — speak replies through the Mac's speakers
            if let on = body["on"] as? Bool { UserDefaults.standard.set(on, forKey: "voice"); if !on { Voice.stop() } }
            pushVoice()
        case "approve": // Kullanıcı pressed Onayla / Reddet on an approval card in this window
            if let id = body["id"] as? String, let allow = body["allow"] as? Bool { resolve(id, allow: allow) }
        case "call":    // {type:"call", id, name}: run a read-only helper (app/bridge.py) and hand its JSON back to the page
            if let id = body["id"] as? String, let name = body["name"] as? String,
               id.range(of: "^[a-z0-9]{1,24}$", options: .regularExpression) != nil,
               name.range(of: "^[a-z_]{1,24}$", options: .regularExpression) != nil { call(id, name) }
        case "mic":     // {type:"mic", on:true|false}: push-to-talk, transcribed on this Mac
            if (body["on"] as? Bool) == true {
                Voice.stop()
                Mic.start { err in self.js("window.jarvisMic && window.jarvisMic(\(err == nil), \(Bridge.quote(err ?? "")))") }
            } else {
                Mic.stop { text in self.js("window.jarvisHeard && window.jarvisHeard(\(Bridge.quote(text)))") }
            }
        default: break
        }
    }

    private func js(_ code: String) { web?.evaluateJavaScript(code, completionHandler: nil) }

    /// A Swift string as a JavaScript string literal.
    static func quote(_ s: String) -> String {
        guard let d = try? JSONSerialization.data(withJSONObject: [s]), let a = String(data: d, encoding: .utf8) else { return "\"\"" }
        return String(a.dropFirst().dropLast())
    }

    private func call(_ id: String, _ name: String) {
        DispatchQueue.global(qos: .userInitiated).async {
            let (out, _) = run(["/usr/bin/python3", root + "/app/bridge.py", name])
            let json = out.trimmingCharacters(in: .whitespacesAndNewlines)
            guard let data = json.data(using: .utf8), (try? JSONSerialization.jsonObject(with: data)) != nil else { return }
            DispatchQueue.main.async { self.js("window.jarvisResult && window.jarvisResult('\(id)', \(json))") }
        }
    }

    /// Ask the page to reload the shared conversation (Telegram + app), e.g. after any answer.
    func sync() { js("window.jarvisSync && window.jarvisSync()") }

    func pushVoice() {
        web?.evaluateJavaScript("window.jarvisVoice && window.jarvisVoice(\(Voice.enabled))", completionHandler: nil)
    }

    /// Pending approvals (tool calls waiting for Kullanıcı) → window.jarvisApprovals([{id, text}])
    func pushApprovals() {
        DispatchQueue.global(qos: .utility).async {
            let (out, _) = run([openclaw, "approvals", "pending", "--json"])
            guard let start = out.firstIndex(of: "{"), let data = String(out[start...]).data(using: .utf8),
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let list = obj["approvals"] as? [[String: Any]] else { return }
            let items: [[String: String]] = list.compactMap { a in
                guard let id = a["id"] as? String else { return nil }
                let text = (a["summary"] ?? a["description"] ?? a["title"] ?? a["command"] ?? "") as? String ?? ""
                return ["id": id, "text": String(text.prefix(600))]
            }
            guard let json = try? JSONSerialization.data(withJSONObject: items), let s = String(data: json, encoding: .utf8) else { return }
            DispatchQueue.main.async {
                self.web?.evaluateJavaScript("window.jarvisApprovals && window.jarvisApprovals(\(s))", completionHandler: nil)
                // Also float the request above whatever app is in front, so he need not come back to this window.
                ApprovalPanel.shared.show(items) { [weak self] id, allow in self?.resolve(id, allow: allow) }
            }
        }
    }

    private func resolve(_ id: String, allow: Bool) {
        guard id.range(of: "^[A-Za-z0-9:_-]{6,120}$", options: .regularExpression) != nil else { return }
        DispatchQueue.global(qos: .userInitiated).async {
            _ = run([openclaw, "approvals", "resolve", id, allow ? "allow-once" : "deny"])
            self.pushApprovals()
        }
    }

    func pushState() {
        guard let data = try? Data(contentsOf: stateURL), (try? JSONSerialization.jsonObject(with: data)) != nil,
              let json = String(data: data, encoding: .utf8) else { return }
        web?.evaluateJavaScript("window.jarvisState && window.jarvisState(\(json))", completionHandler: nil)
    }

    private func reply(_ text: String, ok: Bool) {
        guard let data = try? JSONSerialization.data(withJSONObject: [text]), let arr = String(data: data, encoding: .utf8) else { return }
        DispatchQueue.main.async {
            self.busy = false
            let brain = Bridge.lastBrain
            self.web?.evaluateJavaScript("window.jarvisReply(\(arr)[0], \(ok), '\(brain)')", completionHandler: nil)
            self.pushState()
            self.pushApprovals()
            if ok { Voice.say(text) }
            NotificationCenter.default.post(name: Notification.Name("jarvisChatChanged"), object: nil)
        }
    }

    private func send(_ text: String) {
        if busy { return }
        busy = true
        Voice.stop()
        DispatchQueue.global(qos: .userInitiated).async {
            let (answer, ok) = Bridge.ask(text)
            self.reply(answer, ok: ok)
        }
        // While JARVIS works, a tool may be waiting for approval: look every few seconds.
        func poll() {
            DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
                guard self.busy else { return }
                self.pushApprovals()
                poll()
            }
        }
        poll()
    }

    /// One turn with JARVIS. app/ask.py picks the brain (local Qwen for everyday messages, Claude for thinking),
    /// asks it through OpenClaw and returns JSON; routing can change there without rebuilding this app.
    static var lastBrain = "claude"
    static func ask(_ text: String) -> (String, Bool) {
        let (out, _) = run(["/usr/bin/python3", root + "/app/ask.py", text])
        guard let start = out.lastIndex(of: "{").flatMap({ _ in out.range(of: "{\"text\"")?.lowerBound }),
              let data = String(out[start...]).data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let answer = obj["text"] as? String else {
            return ("Şu an cevap veremedim. Birazdan tekrar dener misin?", false)
        }
        lastBrain = (obj["brain"] as? String) == "local" ? "local" : "claude"
        return (answer, (obj["ok"] as? Bool) ?? false)
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var item: NSStatusItem!
    private let popover = NSPopover()
    private var popWeb: WKWebView!
    private var winWeb: WKWebView?
    private var bridges: [Bridge] = []
    private var window: NSWindow?
    private var timer: Timer?

    func applicationDidFinishLaunching(_ note: Notification) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = item.button {
            button.image = AppDelegate.reactorIcon(alert: false)
            button.toolTip = "JARVIS"
            button.target = self
            button.action = #selector(clicked(_:))
            button.sendAction(on: [.leftMouseUp, .rightMouseUp])
        }
        popWeb = makeWeb(width: 440, height: 640)
        let controller = NSViewController()
        controller.view = popWeb
        popover.contentViewController = controller
        popover.contentSize = NSSize(width: 440, height: 640)
        popover.behavior = .transient
        popover.appearance = NSAppearance(named: .darkAqua)
        timer = Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in self?.refresh() }
        // One conversation everywhere: the popover and the window reload the shared log after every answer, and every
        // 8 seconds so Telegram messages show up here too.
        NotificationCenter.default.addObserver(forName: Notification.Name("jarvisChatChanged"), object: nil, queue: .main) { [weak self] _ in
            self?.bridges.forEach { $0.sync() }
        }
        Timer.scheduledTimer(withTimeInterval: 8, repeats: true) { [weak self] _ in self?.bridges.forEach { $0.sync() } }
        refresh()
        buildMainMenu()
        Control.shared.start()   // screen control requests from the jarvis_screen tool (see Control.swift)
    }

    // Without an Edit menu, ⌘C / ⌘V / ⌘A do not reach the text field.
    private func buildMainMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem(); main.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "JARVIS'i gizle", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "JARVIS uygulamasını kapat", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        let editItem = NSMenuItem(); main.addItem(editItem)
        let edit = NSMenu(title: "Düzen")
        edit.addItem(withTitle: "Geri al", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Kes", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Kopyala", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Yapıştır", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Tümünü seç", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit
        let winItem = NSMenuItem(); main.addItem(winItem)
        let win = NSMenu(title: "Pencere")
        win.addItem(withTitle: "Kapat", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        winItem.submenu = win
        NSApp.mainMenu = main
    }

    // Opening the app again (Finder, Spotlight, Launchpad, Dock) shows the big window.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        openWindow()
        return false
    }

    private func makeWeb(width: CGFloat, height: CGFloat) -> WKWebView {
        let bridge = Bridge()
        let config = WKWebViewConfiguration()
        config.userContentController.add(bridge, name: "jarvis")
        let view = WKWebView(frame: NSRect(x: 0, y: 0, width: width, height: height), configuration: config)
        view.setValue(false, forKey: "drawsBackground")
        bridge.web = view
        bridges.append(bridge)
        view.loadFileURL(hudURL, allowingReadAccessTo: hudURL.deletingLastPathComponent())
        return view
    }

    private func refresh() {
        bridges.forEach { $0.pushState() }
        // Tint the menu bar icon when a team needs attention.
        var alert = false
        if let data = try? Data(contentsOf: stateURL), let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            alert = (obj["health"] as? String ?? "ok") != "ok"
        }
        item.button?.image = AppDelegate.reactorIcon(alert: alert)
    }

    /// Menu bar glyph: a small arc reactor. contentTintColor on a status item renders black on recent macOS
    /// menu bars, so nothing is tinted: normally a template image (macOS colours it white/black to match the bar);
    /// on alert, drawn at render time in the bar's own label colour plus an orange dot.
    static func reactorIcon(alert: Bool) -> NSImage {
        let img = NSImage(size: NSSize(width: 18, height: 18), flipped: false) { _ in
            let ink: NSColor = alert ? .labelColor : .black
            ink.setStroke(); ink.setFill()
            let ring = NSBezierPath(ovalIn: NSRect(x: 1.75, y: 1.75, width: 14.5, height: 14.5)); ring.lineWidth = 1.5; ring.stroke()
            let inner = NSBezierPath(ovalIn: NSRect(x: 5, y: 5, width: 8, height: 8)); inner.lineWidth = 1.6
            inner.setLineDash([2.2, 1.4], count: 2, phase: 0); inner.stroke()
            NSBezierPath(ovalIn: NSRect(x: 7.25, y: 7.25, width: 3.5, height: 3.5)).fill()
            if alert {
                NSColor.systemOrange.setFill()
                NSBezierPath(ovalIn: NSRect(x: 12, y: 12, width: 6, height: 6)).fill()
            }
            return true
        }
        img.isTemplate = !alert
        img.accessibilityDescription = alert ? "JARVIS (dikkat isteyen var)" : "JARVIS"
        return img
    }

    @objc private func clicked(_ sender: NSStatusBarButton) {
        if NSApp.currentEvent?.type == .rightMouseUp { showMenu(); return }
        if popover.isShown { popover.performClose(nil); return }
        refresh()
        NSApp.activate(ignoringOtherApps: true)   // a background app must be active or the transient popover closes at once
        popover.show(relativeTo: sender.bounds, of: sender, preferredEdge: .minY)
        popover.contentViewController?.view.window?.makeKey()
    }

    private func showMenu() {
        let menu = NSMenu()
        menu.addItem(withTitle: "Büyük pencerede aç", action: #selector(openWindow), keyEquivalent: "o").target = self
        if telegramBot != nil {
            menu.addItem(withTitle: "Telegram'da JARVIS'e yaz", action: #selector(openTelegram), keyEquivalent: "t").target = self
        }
        menu.addItem(.separator())
        menu.addItem(withTitle: "JARVIS uygulamasını kapat", action: #selector(quit), keyEquivalent: "q").target = self
        item.menu = menu
        item.button?.performClick(nil)
        item.menu = nil
    }

    @objc private func openWindow() {
        if window == nil {
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1240, height: 800),
                             styleMask: [.titled, .closable, .resizable, .miniaturizable, .fullSizeContentView],
                             backing: .buffered, defer: false)
            w.title = "JARVIS"
            w.titlebarAppearsTransparent = true
            w.isReleasedWhenClosed = false
            w.minSize = NSSize(width: 420, height: 520)
            w.appearance = NSAppearance(named: .darkAqua)
            w.backgroundColor = NSColor(red: 0.02, green: 0.031, blue: 0.051, alpha: 1)
            let web = makeWeb(width: 1240, height: 800)
            winWeb = web
            let host = NSView()
            web.translatesAutoresizingMaskIntoConstraints = false
            host.addSubview(web)
            NSLayoutConstraint.activate([
                web.leadingAnchor.constraint(equalTo: host.leadingAnchor), web.trailingAnchor.constraint(equalTo: host.trailingAnchor),
                web.bottomAnchor.constraint(equalTo: host.bottomAnchor), web.topAnchor.constraint(equalTo: host.topAnchor, constant: 28),
            ])
            w.contentView = host
            w.delegate = self
            w.center()
            window = w
        }
        NSApp.setActivationPolicy(.regular)       // Dock icon while the window is open, so it is easy to find again
        refresh()
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        if let web = winWeb { window?.makeFirstResponder(web) }
    }

    func windowWillClose(_ notification: Notification) {
        NSApp.setActivationPolicy(.accessory)     // back to menu-bar-only; the app keeps running
    }

    @objc private func openTelegram() {
        guard let bot = telegramBot, let url = URL(string: "tg://resolve?domain=\(bot)") else { return }
        NSWorkspace.shared.open(url)
    }

    @objc private func quit() { NSApp.terminate(nil) }
}

// `JARVIS --selftest-screen` checks the screen-control coordinate conversions (unit cases + this Mac's displays).
if CommandLine.arguments.contains("--selftest-screen") { exit(GeometrySelfTest.runAll()) }

// `JARVIS --selftest "mesaj"` runs one chat turn without any window (used to verify the bridge).
if let i = CommandLine.arguments.firstIndex(of: "--selftest"), i + 1 < CommandLine.arguments.count {
    let (answer, ok) = Bridge.ask(CommandLine.arguments[i + 1])
    print(ok ? "OK" : "FAIL", answer)
    exit(ok ? 0 : 1)
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
