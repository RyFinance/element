import AppKit
import WebKit

extension Workstation {
    func runSmokeTest() {
        Task { @MainActor in
            @MainActor func expect(_ label: String, _ test: @MainActor () async throws -> Bool) async throws {
                for _ in 0..<150 {
                    try await Task.sleep(for: .milliseconds(100))
                    if try await test() { print("PASS", label); return }
                }
                print("FAIL", label, "selected:", selector.selectedSegment, "enabled:", enabled)
                print(try await web.evaluateJavaScript("document.body.innerText.slice(0, 240)") ?? "")
                exit(1)
            }
            @MainActor func check(_ js: String) async throws -> Bool {
                try await web.evaluateJavaScript(js) as? Bool == true
            }
            do {
                try await expect("AppKit bridge") { enabled && selector.isEnabled && selector.window != nil }
                try await expect("WebGL structure") {
                    try await check("!!document.querySelector('.viewport canvas')?.getContext('webgl2') && !document.querySelector('header')")
                }
                for index in [1, 2, 3, 0] {
                    selector.selectedSegment = index
                    switchWorkspace()
                    let content = [".workspace", ".discovery", ".phasework, .app > .empty", ".lab"][index]
                    try await expect(pages[index]) { try await check("!!document.querySelector('\(content)')") }
                }
                send("search")
                try await expect("Find material") { try await check("document.activeElement.id === 'search'") }
                send("import")
                try await expect("Import panel") { window.attachedSheet is NSOpenPanel }
                (window.attachedSheet as? NSOpenPanel)?.cancel(nil)
                try await expect("Cancel import") { window.attachedSheet == nil }
                send("export")
                try await expect("Export choices") { try await check("!!document.querySelector('dialog[open] a[download]')") }
                _ = try await web.evaluateJavaScript("document.querySelector('dialog a[download]').click()")
                try await expect("CIF save panel") {
                    (window.attachedSheet as? NSSavePanel)?.nameFieldStringValue.hasSuffix(".cif") == true
                }
                (window.attachedSheet as? NSSavePanel)?.cancel(nil)
                _ = try await web.evaluateJavaScript("document.querySelector('dialog button').click()")
                try await expect("Dismiss export") { enabled && window.attachedSheet == nil }
                showMCP()
                try await expect("Local MCP inventory") {
                    connection.status.stringValue.hasPrefix("Server ready")
                }
                print(connection.status.stringValue)
                exit(0)
            } catch { print("FAIL", error); exit(1) }
        }
    }
}
