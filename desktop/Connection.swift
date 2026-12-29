import AppKit

@MainActor
final class Connection: NSObject {
    struct Probe: Decodable {
        struct Tool: Decodable { let name: String; let readOnly: Bool }
        let tools: [Tool]
        let materials: Int
    }

    let status = NSTextField(labelWithString: "")
    private let details = NSTextField(wrappingLabelWithString: "")
    private lazy var check = NSButton(title: "Test Again", target: self, action: #selector(test))
    private lazy var copyButton = NSButton(title: "Copy Configuration", target: self, action: #selector(copyJSON))
    private let command = root.appendingPathComponent(".venv/bin/element-mcp").path
    private let home = ProcessInfo.processInfo.environment["ELEMENT_HOME"] ?? root.appendingPathComponent(".element").path

    func present(in window: NSWindow) {
        guard window.attachedSheet == nil else { return }
        let panel = NSAlert()
        panel.messageText = "Element MCP"
        panel.informativeText = "Each connected agent starts a local server over stdio. Only share this configuration with clients you trust to read your research and start calculations."
        panel.addButton(withTitle: "Done")
        let area = NSView(frame: NSRect(x: 0, y: 0, width: 476, height: 302))
        status.frame = NSRect(x: 0, y: 277, width: 476, height: 22)
        status.font = .systemFont(ofSize: 14, weight: .semibold)
        details.frame = NSRect(x: 0, y: 92, width: 476, height: 178)
        details.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
        details.isSelectable = true
        let path = NSTextField(labelWithString: command)
        path.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
        path.textColor = .secondaryLabelColor
        path.lineBreakMode = .byTruncatingMiddle
        path.isSelectable = true
        path.toolTip = command
        path.frame = NSRect(x: 0, y: 64, width: 476, height: 20)
        copyButton.title = "Copy Configuration"
        check.frame = NSRect(x: -6, y: 13, width: 110, height: 32)
        copyButton.frame = NSRect(x: 106, y: 13, width: 175, height: 32)
        for view in [status, details, path, check, copyButton] { area.addSubview(view) }
        panel.accessoryView = area
        panel.beginSheetModal(for: window)
        if check.isEnabled { test() }
    }

    @objc private func test() {
        check.isEnabled = false
        status.textColor = .labelColor
        status.stringValue = "Testing the local MCP server…"
        details.stringValue = "Checking the tool list and reading inventory."
        runHelper("--check-mcp") { [self] result in
            check.isEnabled = true
            do {
                let info = try JSONDecoder().decode(Probe.self, from: result.get())
                status.textColor = .systemMint
                status.stringValue = "Server ready   ·   \(info.tools.count) tools   ·   \(info.materials) materials"
                func group(_ readOnly: Bool) -> String {
                    info.tools.filter { $0.readOnly == readOnly }.map(\.name).joined(separator: ", ")
                }
                details.stringValue = "READ ONLY\n\(group(true))\n\nSAVE OR COMPUTE\n\(group(false))"
            } catch {
                status.textColor = .systemOrange
                status.stringValue = "Server unavailable"
                details.stringValue = error.localizedDescription
            }
        }
    }

    @objc private func copyJSON() {
        let config: [String: Any] = ["mcpServers": ["element": ["command": command, "env": ["ELEMENT_HOME": home]]]]
        guard let data = try? JSONSerialization.data(withJSONObject: config, options: [.prettyPrinted, .withoutEscapingSlashes]) else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(String(decoding: data, as: UTF8.self), forType: .string)
        copyButton.title = "Copied"
    }
}
