// The GUI and NX Play use one model and this same validated Python boundary.
import Foundation

enum LauncherAction { case cancel, save, play }

enum AA2Launch {
    // 3 returns to main after saving, without creating the Python/game process.
    static func complete(_ action: LauncherAction, model: LauncherModel) -> Int32 {
        if action == .cancel { return 0 }
        model.apply()
        return action == .play ? 1 : 3
    }

    static func arguments(settings: [Setting], resourcePath: String, describe: Bool) throws -> [String] {
        var args = ["/usr/bin/python3", "-I", "-B", URL(fileURLWithPath: resourcePath).appendingPathComponent("player.py").path]
        let flags = ["DM_UPSCALE": "--scale", "DM_PRESENT_AA": "--aa", "DM_METAL_HUD": "--hud", "DM_ANISO": "--aniso", "DM_TRILINEAR": "--trilinear", "DM_TEXTURE_LOD_BIAS": "--lod"]
        for setting in settings {
            guard let flag = flags[setting.env] else { continue }
            let value = ProcessInfo.processInfo.environment[setting.env] ?? setting.def
            guard setting.accepts(value) else {
                throw NSError(domain: "AA2Settings", code: 3, userInfo: [NSLocalizedDescriptionKey: "保存的画质设置无效，请恢复实验默认值。"])
            }
            args.append(contentsOf: [flag, value])
        }
        if describe { args.append("--describe") }
        return args
    }
}
