import Foundation

/// Optional flags used for smoke tests / screenshots; normal launches ignore them.
enum LaunchOptions {
    static let args = CommandLine.arguments

    static func value(_ flag: String) -> String? {
        guard let i = args.firstIndex(of: flag), i + 1 < args.count else { return nil }
        return args[i + 1]
    }

    static let snapshotPath = value("--snapshot")
    static let exitAfterSnapshot = args.contains("--exit-after-snapshot")
    static let tab = value("--tab").flatMap(AppTab.init(rawValue:))
    static let openNoteId = value("--open-note")
    static let openAttachmentTextId = value("--attachment-text")
    static let previewSourceId = value("--preview-source")
    static let askQuestion = value("--ask")
    static let transcriptionSetupPath = value("--transcription-setup")
    static let sourceDetailId = value("--source-detail")
}
