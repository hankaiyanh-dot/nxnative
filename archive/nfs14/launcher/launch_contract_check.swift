import Foundation

@main struct LaunchContractCheck {
    static func main() throws {
        let file = try JSONDecoder().decode(SettingsFile.self, from: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1])))
        let store = UserDefaults(suiteName: "local.nfs.aa2.contract.\(UUID().uuidString)")!
        store.setVolatileDomain(["launcher.DM_PRESENT_AA": "smaa", "launcher.DM_UPSCALE": "1.5", "launcher.DM_ANISO": "4"], forName: UserDefaults.argumentDomain)
        let model = LauncherModel(file.settings, defaults: store)
        precondition(model.values["DM_PRESENT_AA"] == "smaa", "saved AA must be read by the same model")
        for key in ProcessInfo.processInfo.environment.keys where key.hasPrefix("DM_") { unsetenv(key) }
        model.applySaved()
        let args = try AA2Launch.arguments(settings: file.settings, resourcePath: "/fixture", describe: true)
        precondition(args == ["/usr/bin/python3", "-I", "-B", "/fixture/player.py", "--scale", "1.5", "--aa", "smaa", "--aniso", "4", "--trilinear", "0", "--lod", "0", "--hud", "0", "--describe"], "saved choices must be forwarded without legacy SSAA")
        precondition(store.object(forKey: "launcher.DM_PRESENT_AA") as? String == "smaa", "read-only path cannot change preferences")
        store.setVolatileDomain(["launcher.DM_PRESENT_AA": "fxaa+smaa", "launcher.DM_TEXTURE_LOD_BIAS": "nan"], forName: UserDefaults.argumentDomain)
        let fallback = LauncherModel(file.settings, defaults: store)
        precondition(fallback.values["DM_PRESENT_AA"] == "ssaa")
        precondition(fallback.values["DM_TEXTURE_LOD_BIAS"] == "0")
        setenv("DM_PRESENT_AA", "invalid", 1)
        do {
            _ = try AA2Launch.arguments(settings: file.settings, resourcePath: "/fixture", describe: false)
            preconditionFailure("invalid AA cannot reach Python")
        } catch {}
        let memory = MemoryDefaults()
        let edited = LauncherModel(file.settings, defaults: memory)
        edited.values["DM_PRESENT_AA"] = "fxaa"
        precondition(AA2Launch.complete(.cancel, model: edited) == 0)
        precondition(memory.saved.isEmpty, "cancel cannot persist edits")
        precondition(AA2Launch.complete(.save, model: edited) == 3, "save-only must return without starting the player")
        precondition(memory.saved["launcher.DM_PRESENT_AA"] as? String == "fxaa")
        precondition(memory.syncCount == 1, "save-only must flush preferences before exiting")
        let reloaded = LauncherModel(file.settings, defaults: memory)
        precondition(reloaded.values["DM_PRESENT_AA"] == "fxaa", "NX launch must read save-only choices")
        edited.values["DM_PRESENT_AA"] = "ssaa"
        precondition(AA2Launch.complete(.play, model: edited) == 1)
        precondition(memory.saved["launcher.DM_PRESENT_AA"] == nil, "saving default must remove stale override")
        print("Swift saved launch and save-only contract: passed")
    }
}

final class MemoryDefaults: UserDefaults {
    var saved: [String: Any] = [:]
    var syncCount = 0
    override func object(forKey key: String) -> Any? { saved[key] }
    override func set(_ value: Any?, forKey key: String) { saved[key] = value }
    override func removeObject(forKey key: String) { saved.removeValue(forKey: key) }
    override func synchronize() -> Bool { syncCount += 1; return true }
}
