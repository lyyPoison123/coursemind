import AppKit
import SwiftUI
import UniformTypeIdentifiers

enum AppTab: String, CaseIterable, Identifiable {
    case notes, sources, ask
    var id: String { rawValue }
    var title: String {
        switch self {
        case .notes: return "知识卡片"
        case .sources: return "讲次与课件"
        case .ask: return "问知识库"
        }
    }
}

@MainActor
final class AppState: ObservableObject {
    @Published var state: StateResponse?
    @Published var booting = true
    @Published var bootError: String?
    @Published var tab: AppTab = .notes
    @Published var busyMessage: String?
    @Published var toast: ToastMessage?
    @Published var noteSheet: NoteSheetItem?
    @Published var preview: PreviewItem?
    @Published var attachmentSheet: AttachmentSheetItem?
    @Published var transcriptionSetup: TranscriptionSetupItem?
    @Published var sourceSheet: SourceSheetItem?
    @Published var chat: [ChatMessage] = []
    @Published var isAsking = false

    private let api = APIClient()
    private var bootStarted = false
    private var toastTask: Task<Void, Never>?

    func boot() async {
        guard !bootStarted else { return }
        bootStarted = true
        booting = true
        bootError = nil
        let ok = await LocalServer.shared.ensureRunning()
        if !ok {
            bootError = "没能启动本地服务。\n请确认项目目录里有 .venv/bin/python，并在终端试一次：\n.venv/bin/cm --config demo/cm.toml web --no-open"
            booting = false
            return
        }
        do {
            state = try await api.state()
        } catch {
            bootError = error.localizedDescription
        }
        booting = false
    }

    func retryBoot() async {
        bootStarted = false
        booting = true
        await boot()
    }

    func refresh() async {
        do {
            state = try await api.state()
        } catch {
            showToast(error.localizedDescription, error: true)
        }
    }

    func showToast(_ text: String, error: Bool = false) {
        toastTask?.cancel()
        let t = ToastMessage(text: text, isError: error)
        toast = t
        toastTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: 4_200_000_000)
            guard !Task.isCancelled else { return }
            if self?.toast?.id == t.id { self?.toast = nil }
        }
    }

    // MARK: notes

    func openNote(_ id: String) async {
        do {
            let note = try await api.note(id: id)
            noteSheet = NoteSheetItem(note: note)
        } catch {
            showToast(error.localizedDescription, error: true)
        }
    }

    func reloadNote(id: String) async {
        do {
            let note = try await api.note(id: id)
            noteSheet = NoteSheetItem(note: note)
        } catch {
            showToast(error.localizedDescription, error: true)
        }
    }

    func closeNoteSheet() { noteSheet = nil }

    func openAttachmentText(_ id: String) async {
        do {
            let res = try await api.attachmentText(id: id)
            let a = res.attachment
            let summary = "\(a.filename) · \(a.typeLabel) · \(a.pagesLabel) · \(res.blocks.count) 个文字块"
            attachmentSheet = AttachmentSheetItem(
                title: a.title ?? a.filename,
                summary: summary,
                blocks: res.blocks
            )
        } catch {
            showToast(error.localizedDescription, error: true)
        }
    }

    // MARK: source transcript / 随心记

    func openSource(_ id: String) async {
        do {
            let detail = try await api.sourceDetail(id: id)
            sourceSheet = SourceSheetItem(detail: detail, root: state?.root ?? "")
        } catch {
            showToast(error.localizedDescription, error: true)
        }
    }

    func closeSourceSheet() { sourceSheet = nil }

    func addSourceNote(sourceId: String, timeMs: Int, text: String) async -> Bool {
        do {
            _ = try await api.addSourceNote(sourceId: sourceId, timeMs: timeMs, text: text)
            if let sheet = sourceSheet, sheet.detail.id == sourceId {
                sheet.detail = try await api.sourceDetail(id: sourceId)
            }
            await refresh()
            return true
        } catch {
            showToast("随心记保存失败：\(error.localizedDescription)", error: true)
            return false
        }
    }

    func deleteSourceNote(noteId: Int, sourceId: String) async -> Bool {
        do {
            try await api.deleteSourceNote(id: noteId)
            if let sheet = sourceSheet, sheet.detail.id == sourceId {
                sheet.detail = try await api.sourceDetail(id: sourceId)
            }
            await refresh()
            return true
        } catch {
            showToast("删除失败：\(error.localizedDescription)", error: true)
            return false
        }
    }

    // MARK: attachments / imports

    func pickAttachments(ownerType: String, ownerId: String) {
        let urls = FilePanels.pick(
            types: FilePanels.coursewareTypes,
            multiple: true,
            message: "选择课件或附件：PPTX / PDF / DOCX / TXT / MD"
        )
        guard !urls.isEmpty else { return }
        Task { await attachFiles(ownerType: ownerType, ownerId: ownerId, urls: urls) }
    }

    func attachFiles(ownerType: String, ownerId: String, urls: [URL]) async {
        busyMessage = "正在上传附件…"
        var ok = 0
        defer { busyMessage = nil }
        for url in urls {
            busyMessage = "正在上传并解析 \(url.lastPathComponent)…"
            do {
                let res = try await api.attach(ownerType: ownerType, ownerId: ownerId, fileURL: url)
                ok += 1
                if res.attachment.status != "ready" {
                    showToast(res.attachment.error ?? "没有提取到文字", error: true)
                }
            } catch {
                showToast("\(url.lastPathComponent)：\(error.localizedDescription)", error: true)
            }
        }
        guard ok > 0 else { return }
        await refresh()
        if ownerType == "note", noteSheet?.note.id == ownerId {
            await reloadNote(id: ownerId)
        }
        showToast("已上传 \(ok) 个附件" + (ownerType == "source" ? "，讲次已变为待整合。" : "。"))
    }

    func presentTranscriptionSetup(for url: URL) {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd"
        let modified = (try? url.resourceValues(forKeys: [.contentModificationDateKey]))?.contentModificationDate ?? Date()
        let course = state?.sources.first(where: { !$0.course.isEmpty })?.course ?? "未分类"
        transcriptionSetup = TranscriptionSetupItem(
            url: url,
            defaultTitle: url.deletingPathExtension().lastPathComponent,
            defaultCourse: course,
            defaultDate: formatter.string(from: modified)
        )
    }

    func pickRecording() {
        let urls = FilePanels.pick(
            types: FilePanels.recordingTypes,
            multiple: false,
            message: "选择课堂录音（WAV / M4A / MP3 / FLAC / MP4 / MOV…）"
        )
        guard let url = urls.first else { return }
        presentTranscriptionSetup(for: url)
    }

    func startTranscription(url: URL, title: String, course: String, date: String) async {
        busyMessage = "正在本地转写录音…\n需要几分钟；首次使用会下载 Qwen3-ASR 模型。请保持此窗口打开。"
        defer { busyMessage = nil }
        do {
            let res = try await api.transcribe(
                fileURL: url,
                title: title.trimmingCharacters(in: .whitespacesAndNewlines),
                course: course.trimmingCharacters(in: .whitespacesAndNewlines),
                date: date.trimmingCharacters(in: .whitespacesAndNewlines)
            )
            await refresh()
            tab = .sources
            if res.truncated == true {
                showToast("转写完成，但部分分段达到长度上限，可能不完整。", error: true)
            } else {
                showToast("转写完成：\(res.title ?? res.sourceId ?? url.lastPathComponent) · \(res.lineCount ?? 0) 个时间锚点")
            }
        } catch {
            showToast("录音转写失败：\(error.localizedDescription)", error: true)
        }
    }

    func pickLectures() {
        let urls = FilePanels.pick(
            types: FilePanels.transcriptTypes,
            multiple: true,
            message: "选择已转写的讲次 .md 文件"
        )
        guard !urls.isEmpty else { return }
        Task { await importLectures(urls) }
    }

    func importLectures(_ urls: [URL]) async {
        busyMessage = "正在导入讲次…"
        var ok = 0
        defer { busyMessage = nil }
        for url in urls {
            do {
                let res = try await api.importLecture(fileURL: url)
                ok += 1
                showToast("已导入 \(res.sourceId ?? url.lastPathComponent)")
            } catch {
                showToast("\(url.lastPathComponent)：\(error.localizedDescription)", error: true)
            }
        }
        if ok > 0 { await refresh() }
    }

    // MARK: curator preview / apply

    func startPreview(sourceId: String) async {
        busyMessage = "正在读讲次和课件、整合知识……\n本地模型可能需要 1–3 分钟。"
        defer { busyMessage = nil }
        do {
            let res = try await api.preview(sourceId: sourceId)
            await refresh()
            guard let item = res.item else {
                showToast(res.message ?? "没有待处理的讲次")
                return
            }
            switch item.status {
            case "proposal":
                preview = item
            case "done":
                showToast("模型认为这讲无需改动：" + (item.message ?? ""))
            case "error":
                showToast("没有完成：" + (item.message ?? "未知错误"), error: true)
            default:
                showToast("返回了未知状态：\(item.status)", error: true)
            }
        } catch {
            showToast(error.localizedDescription, error: true)
        }
    }

    func applyPreview() async {
        guard let p = preview, let pid = p.previewId else { return }
        busyMessage = "正在应用改动…"
        defer { busyMessage = nil }
        do {
            let res = try await api.apply(previewId: pid)
            preview = nil
            await refresh()
            tab = .notes
            showToast("已应用 patch #\(res.patchId ?? 0)")
        } catch {
            showToast(error.localizedDescription, error: true)
        }
    }

    func discardPreview() async {
        guard let p = preview, let pid = p.previewId else {
            preview = nil
            return
        }
        preview = nil
        do {
            try await api.discard(previewId: pid)
            await refresh()
            showToast("已放弃这次改动；讲次仍在待整合。")
        } catch {
            showToast(error.localizedDescription, error: true)
        }
    }

    // MARK: ask

    func ask(_ question: String) async {
        let q = question.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty, !isAsking else { return }
        chat.append(ChatMessage(id: UUID(), role: "user", text: q))
        isAsking = true
        defer { isAsking = false }
        do {
            let res = try await api.ask(question: q)
            chat.append(ChatMessage(
                id: UUID(), role: "assistant", text: res.answer,
                tools: res.tools ?? [], added: res.addedQuestions ?? []
            ))
            if let added = res.addedQuestions, !added.isEmpty { await refresh() }
        } catch {
            chat.append(ChatMessage(id: UUID(), role: "assistant", text: error.localizedDescription, isError: true))
        }
    }
}

enum FilePanels {
    static var coursewareTypes: [UTType] {
        var types: [UTType] = [.pdf, .plainText]
        for ext in ["pptx", "docx", "md", "markdown", "txt"] {
            if let t = UTType(filenameExtension: ext) { types.append(t) }
        }
        return types
    }

    static var recordingTypes: [UTType] {
        var types: [UTType] = [.audio, .movie]
        for ext in ["wav", "m4a", "mp3", "aac", "flac", "ogg", "opus", "aiff", "aif", "caf", "mp4", "mov", "m4v", "webm"] {
            if let t = UTType(filenameExtension: ext) { types.append(t) }
        }
        return types
    }

    static var transcriptTypes: [UTType] {
        var types: [UTType] = []
        for ext in ["md", "markdown"] {
            if let t = UTType(filenameExtension: ext) { types.append(t) }
        }
        return types.isEmpty ? [.plainText] : types
    }

    @MainActor
    static func pick(types: [UTType], multiple: Bool, message: String) -> [URL] {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = types
        panel.allowsMultipleSelection = multiple
        panel.canChooseDirectories = false
        panel.canChooseFiles = true
        panel.message = message
        panel.prompt = "选择"
        return panel.runModal() == .OK ? panel.urls : []
    }
}
