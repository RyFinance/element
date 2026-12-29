import AppKit
import WebKit

let origin = URL(string: "http://127.0.0.1:8765/")!
let root = (Bundle.main.infoDictionary?["ElementRoot"] as? String)
    .map { URL(fileURLWithPath: $0) } ?? Bundle.main.bundleURL.deletingLastPathComponent()

@MainActor
final class Workstation: NSObject, NSApplicationDelegate {
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1360, height: 840),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
    let web = WKWebView()
    let loading = NSTextField(labelWithString: "Opening local registry…")
    let pages = ["Structures", "Discovery", "Stability", "Laboratory"]
    lazy var selector = NSSegmentedControl(labels: pages, trackingMode: .selectOne,
                                           target: self, action: #selector(switchWorkspace))
    var enabled = false
    var canExport = false
    var starting = false
    var downloads: [WKDownload: (file: URL, name: String)] = [:]
    var reports: [NSWindow] = []
    let connection = Connection()

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.appearance = NSAppearance(named: .darkAqua)
        installMenus()
        window.title = "Element"
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 900, height: 610)
        window.toolbarStyle = .unified
        let toolbar = NSToolbar(identifier: "Workstation")
        toolbar.delegate = self
        toolbar.displayMode = .iconOnly
        toolbar.centeredItemIdentifiers = [.init("workspaces")]
        window.toolbar = toolbar
        window.backgroundColor = NSColor(srgbRed: 0.067, green: 0.078, blue: 0.09, alpha: 1)
        web.underPageBackgroundColor = window.backgroundColor
        web.uiDelegate = self
        web.navigationDelegate = self
        web.configuration.userContentController.add(self, name: "workspace")
        window.contentView = web
        loading.textColor = .secondaryLabelColor
        loading.translatesAutoresizingMaskIntoConstraints = false
        web.addSubview(loading)
        NSLayoutConstraint.activate([
            loading.centerXAnchor.constraint(equalTo: web.centerXAnchor),
            loading.centerYAnchor.constraint(equalTo: web.centerYAnchor),
        ])
        window.center()
        window.setFrameAutosaveName("ElementWorkstation")
        showWindow()
        connect()
        #if SMOKE
        runSmokeTest()
        #endif
    }

    func showWindow() {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        showWindow()
        return false
    }

    @objc func connect() {
        guard !starting else { return }
        starting = true
        enabled = false
        canExport = false
        selector.isEnabled = false
        window.toolbar?.validateVisibleItems()
        web.isHidden = false
        loading.isHidden = web.url != nil
        runHelper("--check") { [self] result in
            switch result {
            case .success:
                web.load(URLRequest(url: origin, cachePolicy: .reloadIgnoringLocalCacheData))
            case .failure(let error):
                failed(error)
            }
        }
    }

    func failed(_ error: Error) {
        starting = false
        let alert = NSAlert()
        alert.messageText = "Element couldn’t open the workstation"
        alert.informativeText = error.localizedDescription + "\n\nCheck the service on port 8765 and the installation in \(root.path)."
        alert.addButton(withTitle: "Retry")
        alert.addButton(withTitle: "Quit")
        alert.beginSheetModal(for: window) { response in
            if response == .alertFirstButtonReturn { self.connect() }
            else { NSApp.terminate(nil) }
        }
    }
}

// Keep Python startup, including model imports, off the application event loop.
func runHelper(_ mode: String, completion: @escaping @MainActor (Result<Data, Error>) -> Void) {
    DispatchQueue.global(qos: .userInitiated).async {
        let result = Result<Data, Error> {
            let process = Process()
            process.currentDirectoryURL = root
            process.executableURL = root.appendingPathComponent(".venv/bin/python")
            process.arguments = ["scripts/desktop.py", mode]
            let pipe = Pipe()
            process.standardOutput = pipe
            process.standardInput = FileHandle.nullDevice
            try process.run()
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            guard process.terminationStatus == 0 else {
                let reason = mode == "--check" ? "Check .element/server.log for details." :
                    "The MCP check failed. Verify the element-mcp installation and registry."
                throw NSError(domain: "Element", code: Int(process.terminationStatus),
                              userInfo: [NSLocalizedDescriptionKey: reason])
            }
            return data
        }
        DispatchQueue.main.async { completion(result) }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let workstation = Workstation()
app.delegate = workstation
app.run()
