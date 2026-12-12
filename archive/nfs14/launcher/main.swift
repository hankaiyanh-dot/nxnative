import AppKit
import Darwin

@main struct PrivateAA2SettingsApp {
    static func showError(_ message: String) {
        NSApplication.shared.setActivationPolicy(.regular)
        NSApp.activate(ignoringOtherApps: true)
        let alert = NSAlert()
        alert.messageText = "NFS14 抗锯齿实验版未能启动"
        alert.informativeText = message
        alert.addButton(withTitle: "好")
        alert.runModal()
    }

    static func main() {
        if CommandLine.arguments.count == 3 && CommandLine.arguments[1] == "--launch-error" {
            showError(CommandLine.arguments[2])
            return
        }
        let check = CommandLine.arguments.dropFirst().elementsEqual(["--check-settings"])
        let saved = CommandLine.arguments.dropFirst().elementsEqual(["--launch-saved"])
        do {
            guard CommandLine.arguments.count == 1 || check || saved else {
                throw NSError(domain: "AA2Settings", code: 1, userInfo: [NSLocalizedDescriptionKey: "不支持的启动参数。请从 Finder 或 Dock 打开本 App。"])
            }
            guard let res = Bundle.main.resourceURL else {
                throw NSError(domain: "AA2Settings", code: 2, userInfo: [NSLocalizedDescriptionKey: "App 资源缺失，请恢复完整的实验 App。"])
            }
            let data = try Data(contentsOf: res.appendingPathComponent("dm/launcher.json"))
            let file = try JSONDecoder().decode(SettingsFile.self, from: data)
            // Keep this experiment isolated from other launchers and shell overrides.
            for key in ProcessInfo.processInfo.environment.keys where key.hasPrefix("DM_") { unsetenv(key) }
            let shown: Int32 = (check || saved) ? 2 : dmMacLauncher()
            if shown == 0 || shown == 3 { return }
            if shown == 2 { LauncherModel(file.settings).applySaved() }
            let args = try AA2Launch.arguments(settings: file.settings, resourcePath: res.path, describe: check)
            let raw = args.map { strdup($0) } + [nil]
            defer { for item in raw { free(item) } }
            raw.withUnsafeBufferPointer { _ = execv(args[0], $0.baseAddress!) }
            throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno))
        } catch {
            if check || saved { fputs("\(error.localizedDescription)\n", stderr) }
            else { showError(error.localizedDescription) }
            exit(1)
        }
    }
}
