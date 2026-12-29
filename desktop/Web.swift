import AppKit
import WebKit

private func local(_ url: URL?) -> Bool {
    url?.scheme == origin.scheme && url?.host == origin.host && url?.port == origin.port
}

extension Workstation: WKScriptMessageHandler, WKUIDelegate, WKNavigationDelegate, NSWindowDelegate {
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.webView === web, message.frameInfo.isMainFrame, local(message.frameInfo.request.url),
              let state = message.body as? [String: Any], let page = state["page"] as? Int,
              pages.indices.contains(page) else { return }
        selector.selectedSegment = page
        enabled = state["enabled"] as? Bool == true
        canExport = state["canExport"] as? Bool == true
        selector.isEnabled = enabled
        window.toolbar?.validateVisibleItems()
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        if view === web {
            starting = false
            loading.isHidden = true
            window.makeFirstResponder(web)
        }
    }

    func webView(_ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        guard (error as NSError).code != NSURLErrorCancelled else { return }
        if view === web { failed(error) }
        else { NSApp.presentError(error) }
    }

    func webView(_ view: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        webView(view, didFailProvisionalNavigation: navigation, withError: error)
    }

    func webViewWebContentProcessDidTerminate(_ view: WKWebView) {
        if view === web { starting = false; connect() }
        else { view.reload() }
    }

    func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url, local(url) else { decisionHandler(.cancel); return }
        if action.shouldPerformDownload || url.pathExtension == "zip" {
            decisionHandler(.download)
        } else if action.targetFrame == nil && url.path.hasPrefix("/api/benchmarks/") {
            decisionHandler(.cancel)
            let report = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 850, height: 640),
                                  styleMask: [.titled, .closable, .resizable, .miniaturizable],
                                  backing: .buffered, defer: false)
            let reader = WKWebView()
            reader.navigationDelegate = self
            report.title = url.lastPathComponent
            report.contentView = reader
            report.delegate = self
            report.isReleasedWhenClosed = false
            reports.append(report)
            report.center()
            report.makeKeyAndOrderFront(nil)
            reader.load(action.request)
        } else {
            decisionHandler(view === web && url.path != "/" ? .cancel : .allow)
        }
    }

    func windowWillClose(_ notification: Notification) {
        reports.removeAll { $0 === notification.object as? NSWindow }
    }

    func webView(_ view: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationResponsePolicy) -> Void) {
        guard local(response.response.url) else { decisionHandler(.cancel); return }
        decisionHandler(response.canShowMIMEType ? .allow : .download)
    }

    func webView(_ view: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.prompt = "Import"
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { completionHandler($0 == .OK ? panel.urls : nil) }
    }

    func webView(_ view: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: "Continue")
        alert.addButton(withTitle: "Cancel")
        alert.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
    }
}

extension Workstation: WKDownloadDelegate {
    func webView(_ view: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ view: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping @MainActor @Sendable (URL?) -> Void) {
        guard local(response.url), let http = response as? HTTPURLResponse, http.statusCode == 200 else {
            completionHandler(nil)
            let alert = NSAlert()
            alert.messageText = "Element couldn’t export this file."
            alert.beginSheetModal(for: window)
            return
        }
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        do {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false,
                                                    attributes: [.posixPermissions: 0o700])
            let file = folder.appendingPathComponent("export")
            downloads[download] = (file, suggestedFilename)
            completionHandler(file)
        } catch { completionHandler(nil); NSApp.presentError(error) }
    }

    func downloadDidFinish(_ download: WKDownload) {
        guard let (file, name) = downloads.removeValue(forKey: download) else { return }
        let panel = NSSavePanel()
        panel.nameFieldStringValue = name
        panel.beginSheetModal(for: window) { result in
            defer { try? FileManager.default.removeItem(at: file.deletingLastPathComponent()) }
            guard result == .OK, let destination = panel.url else { return }
            do { try Data(contentsOf: file, options: .mappedIfSafe).write(to: destination, options: .atomic) }
            catch { NSApp.presentError(error) }
        }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        if let (file, _) = downloads.removeValue(forKey: download) {
            try? FileManager.default.removeItem(at: file.deletingLastPathComponent())
        }
        if (error as NSError).code != NSURLErrorCancelled { NSApp.presentError(error) }
    }
}
