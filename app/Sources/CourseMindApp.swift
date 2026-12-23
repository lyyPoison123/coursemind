import AppKit
import SwiftUI

final class LocalServer {
    static let shared = LocalServer()
    private var process: Process?
    private var logHandle: FileHandle?
    private let client = APIClient()
    let port = 8765

    var projectRoot: URL {
        if let root = Bundle.main.object(forInfoDictionaryKey: "CMProjectRoot") as? String, !root.isEmpty {
            return URL(fileURLWithPath: root)
        }
        return Bundle.main.bundleURL.deletingLastPathComponent()
    }

    private var pythonURL: URL { projectRoot.appendingPathComponent(".venv/bin/python") }
    private var configURL: URL { projectRoot.appendingPathComponent("demo/cm.toml") }

    func ensureRunning() async -> Bool {
        if await client.health() { return true }
        guard FileManager.default.isExecutableFile(atPath: pythonURL.path) else { return false }
        let cmDir = projectRoot.appendingPathComponent(".cm", isDirectory: true)
        try? FileManager.default.createDirectory(at: cmDir, withIntermediateDirectories: true)
        let logURL = cmDir.appendingPathComponent("app-server.log")
        if !FileManager.default.fileExists(atPath: logURL.path) {
            FileManager.default.createFile(atPath: logURL.path, contents: nil)
        }
        if let fh = try? FileHandle(forWritingTo: logURL) {
            _ = try? fh.seekToEnd()
            logHandle = fh
        }
        let p = Process()
        p.executableURL = pythonURL
        p.currentDirectoryURL = projectRoot
        p.arguments = ["-m", "cm", "--config", configURL.path, "web", "--no-open", "--port", String(port)]
        if let fh = logHandle {
            p.standardOutput = fh
            p.standardError = fh
        }
        do {
            try p.run()
        } catch {
            return false
        }
        process = p
        // The Python server usually is ready in well under a second; the model is only
        // loaded lazily when sync/ask is first used.
        for _ in 0..<80 {
            try? await Task.sleep(nanoseconds: 250_000_000)
            if await client.health() { return true }
            if !p.isRunning { break }
        }
        return false
    }

    func stopIfOwned() {
        if let p = process, p.isRunning { p.terminate() }
        process = nil
        try? logHandle?.close()
        logHandle = nil
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        LocalServer.shared.stopIfOwned()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.activate(ignoringOtherApps: true)
    }
}

@main
struct CourseMindApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var app = AppState()

    var body: some Scene {
        WindowGroup("课堂知识库") {
            RootView()
                .environmentObject(app)
                .frame(minWidth: 1000, minHeight: 680)
                .preferredColorScheme(.light)
        }
        .defaultSize(width: 1160, height: 820)
        .windowResizability(.contentMinSize)
    }
}
