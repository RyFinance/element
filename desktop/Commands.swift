import AppKit
import WebKit


extension Workstation: NSToolbarDelegate, NSMenuItemValidation, NSToolbarItemValidation {
    func installMenus() {
        let bar = NSMenu()
        func menu(_ title: String) -> NSMenu {
            let submenu = NSMenu(title: title)
            bar.addItem(withTitle: title, action: nil, keyEquivalent: "").submenu = submenu
            return submenu
        }
        func command(_ menu: NSMenu, _ title: String, _ key: String, _ name: String) {
            let item = menu.addItem(withTitle: title, action: #selector(dispatchMenu), keyEquivalent: key)
            item.target = self
            item.representedObject = name
        }
        let app = menu("Element")
        app.addItem(withTitle: "About Element", action: #selector(NSApp.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(withTitle: "MCP Connection…", action: #selector(showMCP), keyEquivalent: ",").target = self
        app.addItem(.separator())
        app.addItem(withTitle: "Hide Element", action: #selector(NSApp.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: "Hide Others", action: #selector(NSApp.hideOtherApplications(_:)), keyEquivalent: "h").keyEquivalentModifierMask = [.option, .command]
        app.addItem(withTitle: "Show All", action: #selector(NSApp.unhideAllApplications(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(withTitle: "Quit Element", action: #selector(NSApp.terminate(_:)), keyEquivalent: "q")
        let file = menu("File")
        command(file, "New Campaign…", "n", "campaign")
        command(file, "Generate Structure…", "g", "generate")
        command(file, "Import Structure…", "o", "import")
        command(file, "Export Structure…", "e", "export")
        file.addItem(.separator())
        file.addItem(withTitle: "Close Window", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        let edit = menu("Edit")
        for (title, key, action) in [("Undo", "z", "undo:"), ("Redo", "Z", "redo:"),
            ("Cut", "x", "cut:"), ("Copy", "c", "copy:"), ("Paste", "v", "paste:"),
            ("Select All", "a", "selectAll:")] {
            edit.addItem(withTitle: title, action: NSSelectorFromString(action), keyEquivalent: key)
        }
        command(edit, "Find Material", "f", "search")
        let view = menu("View")
        for (i, page) in pages.enumerated() { command(view, page, String(i + 1), page) }
        view.addItem(.separator())
        command(view, "Workspace Layout…", "l", "layout")
        view.addItem(withTitle: "Reconnect and Reload", action: #selector(connect), keyEquivalent: "r").target = self
        view.addItem(withTitle: "Enter Full Screen", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f").keyEquivalentModifierMask = [.control, .command]
        let windows = menu("Window")
        windows.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windows.addItem(withTitle: "Zoom", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        NSApp.windowsMenu = windows
        command(menu("Help"), "Workstation Controls", "?", "help")
        NSApp.mainMenu = bar
    }

    func send(_ name: String) {
        guard enabled else { return }
        web.callAsyncJavaScript("window.dispatchEvent(new CustomEvent('element-command', {detail: name}))",
                                arguments: ["name": name], in: nil, in: .page) { _ in }
    }

    @objc func dispatchMenu(_ item: NSMenuItem) { send(item.representedObject as! String) }
    @objc func switchWorkspace() { send(pages[selector.selectedSegment]) }
    @objc func toolbarAction(_ item: NSToolbarItem) { send(item.itemIdentifier.rawValue) }
    @objc func showMCP() {
        showWindow()
        connection.present(in: window)
    }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        if item.action == #selector(showMCP) { return window.attachedSheet == nil }
        guard window.isKeyWindow else { return false }
        if item.action == #selector(connect) { return !starting }
        guard let name = item.representedObject as? String else { return true }
        if let index = pages.firstIndex(of: name) {
            item.state = index == selector.selectedSegment ? .on : .off
        }
        return name == "export" ? canExport : enabled
    }

    func validateToolbarItem(_ item: NSToolbarItem) -> Bool {
        item.itemIdentifier.rawValue == "mcp" || enabled
    }

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        toolbarDefaultItemIdentifiers(toolbar)
    }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.flexibleSpace, .init("workspaces"), .flexibleSpace, .init("campaign"), .init("layout"), .init("mcp"), .init("help")]
    }

    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        let item = NSToolbarItem(itemIdentifier: id)
        if id.rawValue == "workspaces" {
            item.label = "Workspace"
            selector.selectedSegment = 0
            selector.segmentStyle = .texturedRounded
            item.view = selector
            return item
        }
        let options = ["campaign": ("New Campaign", "plus"), "layout": ("Workspace Layout", "rectangle.split.3x1"),
                       "mcp": ("MCP Connection", "cable.connector"), "help": ("Workstation Controls", "questionmark.circle")]
        guard let (title, icon) = options[id.rawValue] else { return nil }
        item.label = title
        item.toolTip = title
        item.image = NSImage(systemSymbolName: icon, accessibilityDescription: title)
        item.target = self
        item.action = id.rawValue == "mcp" ? #selector(showMCP) : #selector(toolbarAction)
        return item
    }
}
