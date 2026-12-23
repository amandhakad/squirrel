// squirrel spotlight: a floating search panel on a global hotkey (⌘Space).
// The panel shows http://127.0.0.1:4004/spotlight; all search logic lives in the Python server.
import Cocoa
import WebKit
import Carbon.HIToolbox

let PAGE = URL(string: "http://127.0.0.1:4004/spotlight")!
let WEB_UI = URL(string: "http://127.0.0.1:4004/")!
let WIDTH: CGFloat = 720

final class Panel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
}

// sqicon:///Applications/Safari.app -> that app's icon as PNG, cached
final class IconScheme: NSObject, WKURLSchemeHandler {
    var cache: [String: Data] = [:]
    func webView(_ w: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url else { return }
        let path = url.path.removingPercentEncoding ?? url.path
        let png = cache[path] ?? {
            let img = NSWorkspace.shared.icon(forFile: path)
            let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 64, pixelsHigh: 64, bitsPerSample: 8,
                                       samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                       colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
            img.draw(in: NSRect(x: 0, y: 0, width: 64, height: 64))
            NSGraphicsContext.restoreGraphicsState()
            let d = rep.representation(using: .png, properties: [:]) ?? Data()
            cache[path] = d
            return d
        }()
        task.didReceive(URLResponse(url: url, mimeType: "image/png", expectedContentLength: png.count, textEncodingName: nil))
        task.didReceive(png)
        task.didFinish()
    }
    func webView(_ w: WKWebView, stop task: WKURLSchemeTask) {}
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    var panel: Panel!
    var web: WKWebView!
    var status: NSStatusItem!
    var hotKey: EventHotKeyRef?
    var loaded = false
    let icons = IconScheme()

    func applicationDidFinishLaunching(_ n: Notification) {
        NSApp.setActivationPolicy(.accessory)   // no Dock icon, no app menu

        // ⌘V/⌘C/⌘X/⌘A/⌘Z reach text fields through the Edit menu, so give the app a (hidden) one
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        let editItem = NSMenuItem()
        editItem.submenu = edit
        let mainMenu = NSMenu()
        mainMenu.addItem(editItem)
        NSApp.mainMenu = mainMenu

        let cfg = WKWebViewConfiguration()
        cfg.userContentController.add(self, name: "sq")
        cfg.setURLSchemeHandler(icons, forURLScheme: "sqicon")
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: WIDTH, height: 72), configuration: cfg)
        web.setValue(false, forKey: "drawsBackground")
        web.navigationDelegate = self
        web.autoresizingMask = [.width, .height]

        panel = Panel(contentRect: NSRect(x: 0, y: 0, width: WIDTH, height: 72),
                      styleMask: [.borderless, .fullSizeContentView], backing: .buffered, defer: false)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.level = .popUpMenu
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .transient]
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.delegate = self
        panel.contentView = web
        load()

        status = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        status.button?.title = "🐿️"
        let menu = NSMenu()
        menu.addItem(withTitle: "Search  (⌘Space)", action: #selector(show), keyEquivalent: "").target = self
        menu.addItem(withTitle: "Open squirrel in browser", action: #selector(openWeb), keyEquivalent: "").target = self
        menu.addItem(.separator())
        menu.addItem(withTitle: "Quit", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "")
        status.menu = menu

        registerHotKey()
    }

    // ⌘Space via Carbon: works system-wide and needs no Accessibility permission.
    // Spotlight must be moved off ⌘Space first (System Settings → Keyboard → Keyboard Shortcuts → Spotlight).
    func registerHotKey() {
        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, ctx in
            let app = Unmanaged<App>.fromOpaque(ctx!).takeUnretainedValue()
            DispatchQueue.main.async { app.toggle() }
            return noErr
        }, 1, &spec, Unmanaged.passUnretained(self).toOpaque(), nil)
        let id = EventHotKeyID(signature: OSType(0x5351_5254), id: 1)   // 'SQRT'
        let err = RegisterEventHotKey(UInt32(kVK_Space), UInt32(cmdKey), id, GetApplicationEventTarget(), 0, &hotKey)
        if err != noErr { NSLog("squirrel: could not register ⌘Space (taken by another app?), error \(err)") }
    }

    func load() { loaded = false; web.load(URLRequest(url: PAGE)) }

    func toggle() { panel.isVisible ? hide(returnFocus: true) : show() }

    @objc func show() {
        if !loaded { load() }
        // centred horizontally, a fifth of the way down the screen the mouse is on
        let mouse = NSEvent.mouseLocation
        let screen = NSScreen.screens.first { NSMouseInRect(mouse, $0.frame, false) } ?? NSScreen.main!
        let f = screen.visibleFrame, h = panel.frame.height
        panel.setFrame(NSRect(x: f.midX - WIDTH / 2, y: f.maxY - f.height * 0.2 - h, width: WIDTH, height: h), display: true)
        NSApp.activate(ignoringOtherApps: true)
        panel.makeKeyAndOrderFront(nil)
        panel.makeFirstResponder(web)
        web.evaluateJavaScript("window.sqShow && sqShow()")
    }

    func hide(returnFocus: Bool) {
        guard panel.isVisible else { return }
        panel.orderOut(nil)
        web.evaluateJavaScript("window.sqHide && sqHide()")   // re-locks passwords
        if returnFocus { NSApp.hide(nil) }   // hands focus back to the app you were in
    }

    @objc func openWeb() { NSWorkspace.shared.open(WEB_UI) }

    // clicking anywhere else closes the panel
    func windowDidResignKey(_ n: Notification) { hide(returnFocus: false) }

    func userContentController(_ c: WKUserContentController, didReceive msg: WKScriptMessage) {
        guard let d = msg.body as? [String: Any], let action = d["action"] as? String else { return }
        switch action {
        case "hide":
            hide(returnFocus: true)
        case "copy":
            let pb = NSPasteboard.general, text = d["text"] as? String ?? ""
            pb.clearContents()
            pb.setString(text, forType: .string)
            if d["secret"] as? Bool == true {
                // ask clipboard managers (Paste etc.) not to save it, and clear it after 45s if still there
                pb.setString("", forType: NSPasteboard.PasteboardType("org.nspasteboard.ConcealedType"))
                pb.setString("", forType: NSPasteboard.PasteboardType("org.nspasteboard.TransientType"))
                let n = pb.changeCount
                DispatchQueue.main.asyncAfter(deadline: .now() + 45) {
                    if pb.changeCount == n { pb.clearContents() }
                }
            }
            hide(returnFocus: true)
        case "open":
            hide(returnFocus: false)
            // only web links and .app bundles; never arbitrary files or other URL schemes
            if let s = d["url"] as? String, let u = URL(string: s),
               ["http", "https"].contains(u.scheme?.lowercased() ?? "") || (u.isFileURL && u.path.hasSuffix(".app")) {
                NSWorkspace.shared.open(u)
            }
        case "height":
            guard let h = (d["h"] as? NSNumber)?.doubleValue else { return }
            var fr = panel.frame
            let top = fr.maxY
            fr.size.height = min(max(CGFloat(h), 60), 700)
            fr.origin.y = top - fr.size.height
            panel.setFrame(fr, display: true)
            panel.invalidateShadow()
        default: break
        }
    }

    // the panel only ever shows squirrel's own page (or the built-in "server down" message)
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let u = a.request.url
        let ok = u?.scheme == "about" || (u?.host == PAGE.host && u?.port == PAGE.port)
        decisionHandler(ok ? .allow : .cancel)
    }

    func webView(_ w: WKWebView, didFinish nav: WKNavigation!) { loaded = w.url?.host == PAGE.host }

    func webView(_ w: WKWebView, didFailProvisionalNavigation nav: WKNavigation!, withError e: Error) { serverDown() }
    func webView(_ w: WKWebView, didFail nav: WKNavigation!, withError e: Error) { serverDown() }

    // server not running: say so, and retry the next time the panel opens
    func serverDown() {
        web.loadHTMLString("""
            <body style="margin:0;background:transparent;font:15px -apple-system;color:#958f86">
            <div style="background:#2b2926;border-radius:16px;padding:22px;text-align:center">
            🐿️ squirrel server is not running on port 4004.</div>
            <script>onkeydown=e=>{if(e.key==='Escape')webkit.messageHandlers.sq.postMessage({action:'hide'})}</script></body>
            """, baseURL: nil)
        loaded = false
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.run()
