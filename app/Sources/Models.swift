import Combine
import Foundation

// Mirrors the JSON emitted by cm/web.py. The decoder uses .convertFromSnakeCase.

struct Stats: Decodable {
    let sources: Int
    let sourcesPending: Int
    let notes: Int
    let notesAll: Int
    let edges: Int
    let evidence: Int
    let attachments: Int
    let attachmentPages: Int
    let questionsOpen: Int
    let conflictsOpen: Int
    let patches: Int
    let patchesApplied: Int
    let merged: Int
}

struct AttachmentItem: Decodable, Identifiable, Hashable {
    let id: String
    let ownerType: String?
    let ownerId: String?
    let ownerTitle: String?
    let filename: String
    let title: String?
    let fileType: String?
    let pageCount: Int?
    let blockCount: Int?
    let status: String?
    let error: String?
    let path: String?

    var isReady: Bool { status == "ready" }
    var typeLabel: String { (fileType ?? "file").uppercased() }
    var pagesLabel: String { pageCount.map { "\($0) 页" } ?? "? 页" }
}

struct QuestionItem: Decodable, Identifiable {
    let id: Int
    let text: String
    let noteId: String?
    let noteTitle: String?
    let origin: String?
    let createdAt: String?
}

struct ConflictItem: Decodable, Identifiable {
    let id: Int
    let noteId: String?
    let claimA: String
    let claimB: String
    let reason: String?
    let status: String?
    let noteTitle: String?
}

struct PatchItem: Decodable, Identifiable {
    let id: Int
    let sourceId: String?
    let summary: String
    let status: String
    let createdAt: String?
    let appliedAt: String?
    let undoneAt: String?
    let ops: [String]?
}

struct NoteSummary: Decodable, Identifiable {
    let id: String
    let title: String
    let kind: String
    let summary: String
    let version: Int
    let course: String
    let updatedAt: String?
    let attachments: [AttachmentItem]?
    let evidenceCount: Int?
}

struct SourceItem: Decodable, Identifiable {
    let id: String
    let title: String
    let course: String
    let date: String?
    let status: String
    let createdAt: String?
    let processedAt: String?
    let attachments: [AttachmentItem]?

    var isPending: Bool { status == "pending" }
    var statusLabel: String {
        switch status {
        case "pending": return "待整合"
        case "processed": return "已整合"
        default: return status
        }
    }
}

struct StateResponse: Decodable {
    let root: String
    let provider: String
    let model: String
    let stats: Stats
    let notes: [NoteSummary]
    let sources: [SourceItem]
    let attachments: [AttachmentItem]
    let questions: [QuestionItem]
    let conflicts: [ConflictItem]
    let patches: [PatchItem]
}

struct EvidenceItem: Decodable, Identifiable, Hashable {
    let sourceId: String?
    let startMs: Int?
    let endMs: Int?
    let time: String?
    let quote: String
    let attachmentId: String?
    let locator: String?

    var id: String {
        if let a = attachmentId { return "\(a)|\(locator ?? "")|\(quote)" }
        return "\(sourceId ?? "")|\(time ?? "")|\(quote)"
    }
    var isSlide: Bool { attachmentId != nil }
    var locationLabel: String {
        if let a = attachmentId { return "\(a) · \(locator ?? "")" }
        return "\(sourceId ?? "?") · \(time ?? "")"
    }
}

struct LinkOut: Decodable, Identifiable {
    let to: String
    let toTitle: String?
    let relation: String?
    let reason: String?
    var id: String { to + "|" + (relation ?? "") }
}

struct LinkIn: Decodable, Identifiable {
    let from: String
    let fromTitle: String?
    let relation: String?
    let reason: String?
    var id: String { from + "|" + (relation ?? "") }
}

struct NoteDetail: Decodable, Identifiable {
    let id: String
    let title: String
    let kind: String
    let course: String
    let summary: String
    let version: Int
    let status: String
    let body: String
    let evidence: [EvidenceItem]
    let attachments: [AttachmentItem]?
    let linksOut: [LinkOut]?
    let linksIn: [LinkIn]?
    let conflicts: [ConflictItem]?
    let openQuestions: [QuestionItem]?
    let updatedAt: String?
    let createdAt: String?
}

struct AttachmentBlock: Decodable, Hashable {
    let seq: Int
    let locator: String
    let text: String
}

struct AttachmentDetailResponse: Decodable {
    let attachment: AttachmentItem
    let blocks: [AttachmentBlock]
}

struct PreviewItem: Decodable, Identifiable {
    let status: String
    let sourceId: String?
    let title: String?
    let message: String?
    let previewId: String?
    let summary: String?
    let diff: String?
    let nOps: Int?

    var id: String { previewId ?? sourceId ?? "preview" }
}

struct SyncPreviewResponse: Decodable {
    let item: PreviewItem?
    let message: String?
}

struct ApplyResponse: Decodable {
    let patchId: Int?
    let sourceId: String?
}

struct ImportResponse: Decodable {
    let sourceId: String?
    let status: String?
}

struct TranscribeResponse: Decodable {
    let ok: Bool?
    let sourceId: String?
    let status: String?
    let title: String?
    let course: String?
    let date: String?
    let language: String?
    let durationSec: Double?
    let model: String?
    let transcriptPath: String?
    let lineCount: Int?
    let truncated: Bool?
}

struct SourceSegment: Decodable, Identifiable, Hashable {
    let seq: Int
    let startMs: Int
    let endMs: Int
    let text: String
    var id: Int { seq }
}

struct SourceNote: Decodable, Identifiable, Hashable {
    let id: Int
    let sourceId: String?
    let timeMs: Int
    let text: String
    let createdAt: String?
}

struct SourceDetail: Decodable {
    let id: String
    let title: String
    let course: String
    let date: String
    let status: String
    let createdAt: String?
    let processedAt: String?
    let segments: [SourceSegment]
    let notes: [SourceNote]
    let audioPath: String?
}

struct SourceDetailResponse: Decodable {
    let source: SourceDetail
}

struct SourceNoteResponse: Decodable {
    let note: SourceNote?
}

struct SourceNoteDeleteResponse: Decodable {
    let ok: Bool?
    let deleted: Bool?
}

struct AttachSummary: Decodable {
    let id: String
    let filename: String
    let fileType: String?
    let pageCount: Int?
    let blockCount: Int?
    let status: String?
    let error: String?
}

struct AttachResponse: Decodable {
    let created: Bool?
    let attachment: AttachSummary
}

struct AskResponse: Decodable {
    let answer: String
    let tools: [String]?
    let addedQuestions: [String]?
}

struct BasicResponse: Decodable {
    let ok: Bool?
}

// Local-only UI state

struct ChatMessage: Identifiable, Equatable {
    let id: UUID
    let role: String        // "user" | "assistant"
    var text: String
    var tools: [String] = []
    var added: [String] = []
    var isError: Bool = false
}

struct ToastMessage: Identifiable, Equatable {
    let id = UUID()
    let text: String
    let isError: Bool
}

struct NoteSheetItem: Identifiable {
    let id = UUID()
    let note: NoteDetail
}

struct AttachmentSheetItem: Identifiable {
    let id = UUID()
    let title: String
    let summary: String
    let blocks: [AttachmentBlock]
}

struct TranscriptionSetupItem: Identifiable {
    let id = UUID()
    let url: URL
    let defaultTitle: String
    let defaultCourse: String
    let defaultDate: String
}

final class SourceSheetItem: Identifiable, ObservableObject {
    let id = UUID()
    @Published var detail: SourceDetail
    let root: String

    init(detail: SourceDetail, root: String) {
        self.detail = detail
        self.root = root
    }

    var audioURL: URL? {
        guard let path = detail.audioPath, !path.isEmpty else { return nil }
        return URL(fileURLWithPath: root).appendingPathComponent(path)
    }
}
