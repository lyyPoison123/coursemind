import AVFoundation
import Foundation
import SwiftUI

@MainActor
final class LectureAudioPlayer: ObservableObject {
    @Published var currentTime: Double = 0
    @Published var duration: Double = 0
    @Published var isPlaying = false
    @Published var errorMessage: String?

    private var player: AVPlayer?
    private var timeObserver: Any?
    private var endObserver: NSObjectProtocol?

    var available: Bool { player != nil }

    init(url: URL?) {
        guard let url, FileManager.default.fileExists(atPath: url.path) else { return }
        let item = AVPlayerItem(url: url)
        let p = AVPlayer(playerItem: item)
        p.actionAtItemEnd = .pause
        player = p
        isPlaying = false

        timeObserver = p.addPeriodicTimeObserver(
            forInterval: CMTime(seconds: 0.25, preferredTimescale: 600),
            queue: .main
        ) { [weak self] time in
            let sec = time.seconds
            let playing = p.timeControlStatus == .playing
            Task { @MainActor [weak self] in
                guard let self else { return }
                if sec.isFinite { self.currentTime = max(0, sec) }
                self.isPlaying = playing
            }
        }

        endObserver = NotificationCenter.default.addObserver(
            forName: .AVPlayerItemDidPlayToEndTime,
            object: item,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.isPlaying = false
                self?.currentTime = 0
            }
        }

        Task { @MainActor [weak self] in
            let asset = AVURLAsset(url: url)
            if let d = try? await asset.load(.duration) {
                let sec = d.seconds
                if sec.isFinite { self?.duration = max(0, sec) }
            } else {
                self?.errorMessage = "无法读取录音时长"
            }
        }
    }

    deinit {
        if let timeObserver, let player {
            player.removeTimeObserver(timeObserver)
        }
        if let endObserver { NotificationCenter.default.removeObserver(endObserver) }
    }

    func togglePlay() {
        guard let p = player else { return }
        if p.timeControlStatus == .playing {
            p.pause()
            isPlaying = false
        } else {
            if duration > 0 && currentTime >= duration - 0.2 { seek(to: 0) }
            p.play()
            isPlaying = true
        }
    }

    func pause() {
        player?.pause()
        isPlaying = false
    }

    func seek(to seconds: Double) {
        guard let p = player else { return }
        let target = max(0, min(seconds, max(0, duration)))
        p.seek(to: CMTime(seconds: target, preferredTimescale: 600),
               toleranceBefore: .zero, toleranceAfter: .zero)
        currentTime = target
    }
}

private func fmtMilliseconds(_ ms: Int) -> String {
    let total = max(0, ms) / 1000
    return String(format: "%02d:%02d:%02d", total / 3600, (total % 3600) / 60, total % 60)
}

private func fmtSeconds(_ seconds: Double) -> String {
    fmtMilliseconds(Int(max(0, seconds) * 1000))
}

struct SourceDetailSheet: View {
    @EnvironmentObject var app: AppState
    @ObservedObject var item: SourceSheetItem
    @StateObject private var player: LectureAudioPlayer
    @State private var draft = ""
    @State private var anchoredMs: Int?
    @State private var isSaving = false
    @State private var deletingId: Int?
    @FocusState private var composerFocused: Bool

    init(item: SourceSheetItem) {
        _item = ObservedObject(wrappedValue: item)
        _player = StateObject(wrappedValue: LectureAudioPlayer(url: item.audioURL))
    }

    private var detail: SourceDetail { item.detail }
    private var targetMs: Int { anchoredMs ?? Int((player.currentTime * 1000).rounded()) }
    private var hasAudio: Bool { player.available }
    private var hasDraft: Bool { !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider().overlay(Color.cmLine)
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    metaLine
                    if hasAudio {
                        audioPlayer
                    } else {
                        Text("这个讲次没有保存录音文件。仍可点击逐字稿的时间，在对应位置记下你的想法。")
                            .font(.system(size: 12.5))
                            .foregroundColor(.cmMuted)
                            .padding(11)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(Color.cmSoft)
                            .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                    }

                    composer
                    if !detail.notes.isEmpty { notesSection }
                    transcriptSection
                }
                .padding(.horizontal, 26)
                .padding(.vertical, 16)
            }
        }
        .frame(minWidth: 720, idealWidth: 820, maxWidth: 980, minHeight: 580, idealHeight: 760, maxHeight: 920)
        .background(Color.cmPaper)
        .onDisappear { player.pause() }
    }

    private var header: some View {
        HStack(alignment: .center) {
            Text("LECTURE NOTES · 随心记")
                .font(.system(size: 10.5, weight: .semibold))
                .tracking(1.5)
                .foregroundColor(.cmFaint)
            Spacer()
            Button("关闭") { app.closeSourceSheet() }
                .buttonStyle(CMGhostButtonStyle(small: true))
        }
        .padding(.horizontal, 26)
        .padding(.top, 18)
        .padding(.bottom, 10)
    }

    private var metaLine: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(detail.title)
                .font(.system(size: 28, weight: .semibold, design: .serif))
                .foregroundColor(.cmInk)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 7) {
                Chip(text: detail.course.isEmpty ? "未分类" : detail.course, bg: Color(cmHex: 0xEEF0E8), fg: Color(cmHex: 0x546357))
                if !detail.date.isEmpty {
                    Text(detail.date).font(.system(size: 12)).foregroundColor(.cmMuted)
                }
                Text("· \(detail.id)").font(.system(size: 12)).foregroundColor(.cmMuted)
                Text("· \(detail.segments.count) 段 · \(detail.notes.count) 条随心记")
                    .font(.system(size: 12))
                    .foregroundColor(.cmMuted)
            }
        }
    }

    private var audioPlayer: some View {
        HStack(spacing: 12) {
            Button { player.togglePlay() } label: {
                Image(systemName: player.isPlaying ? "pause.fill" : "play.fill")
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundColor(Color.cmPaper)
                    .frame(width: 38, height: 38)
                    .background(Color.cmGreen)
                    .clipShape(Circle())
            }
            .buttonStyle(.plain)
            .help(player.isPlaying ? "暂停" : "播放课堂录音")

            VStack(alignment: .leading, spacing: 4) {
                HStack {
                    Text("课堂录音").font(.system(size: 12, weight: .medium)).foregroundColor(.cmMuted)
                    Spacer()
                    Text("\(fmtSeconds(player.currentTime)) / \(fmtSeconds(player.duration))")
                        .font(.system(size: 12, design: .monospaced))
                        .foregroundColor(.cmMuted)
                }
                Slider(
                    value: Binding(
                        get: { player.currentTime },
                        set: { player.seek(to: $0) }
                    ),
                    in: 0...max(player.duration, 0.1)
                )
                .tint(.cmGreen)
                .disabled(player.duration <= 0)
                if let err = player.errorMessage {
                    Text(err).font(.system(size: 11)).foregroundColor(.cmRose)
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .background(Color.cmSoft)
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
    }

    private var composer: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("随心记")
                    .font(.system(size: 16, weight: .semibold))
                Text("写下此刻的想法、疑问或老师补充")
                    .font(.system(size: 12))
                    .foregroundColor(.cmMuted)
                Spacer()
                Text("记在 \(fmtMilliseconds(targetMs))")
                    .font(.system(size: 12, design: .monospaced))
                    .foregroundColor(.cmGreen2)
            }

            TextField("随手写一点……", text: $draft, axis: .vertical)
                .textFieldStyle(.plain)
                .font(.system(size: 14))
                .lineLimit(2...6)
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(Color.cmPaper)
                .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                        .stroke(Color.cmLineStrong, lineWidth: 1)
                )
                .focused($composerFocused)
                .disabled(isSaving)
                .onChange(of: draft) { old, new in
                    let oldTrim = old.trimmingCharacters(in: .whitespacesAndNewlines)
                    let newTrim = new.trimmingCharacters(in: .whitespacesAndNewlines)
                    if oldTrim.isEmpty && !newTrim.isEmpty && anchoredMs == nil {
                        anchoredMs = max(0, Int((player.currentTime * 1000).rounded()))
                    }
                    if newTrim.isEmpty { anchoredMs = nil }
                }

            HStack(spacing: 8) {
                if anchoredMs != nil {
                    Button("改用当前播放位置") { anchoredMs = nil }
                        .buttonStyle(SmallLinkButtonStyle())
                }
                if !hasAudio {
                    Text("点下方逐字稿时间戳来选位置")
                        .font(.system(size: 11.5))
                        .foregroundColor(.cmFaint)
                }
                Spacer()
                Button("记下") {
                    Task { await submitNote() }
                }
                .buttonStyle(CMPrimaryButtonStyle(small: true))
                .disabled(!hasDraft || isSaving)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 14)
        .background(Color(cmHex: 0xF4F8F4))
        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .stroke(Color(cmHex: 0xD7E3DA), lineWidth: 1)
        )
    }

    private var notesSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 7) {
                Text("我的随心记").font(.system(size: 16, weight: .semibold))
                Text("\(detail.notes.count)")
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmMuted)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2)
                    .background(Color(cmHex: 0xEEEEE6))
                    .clipShape(Capsule())
                Spacer()
            }
            VStack(alignment: .leading, spacing: 7) {
                ForEach(detail.notes) { note in
                    HStack(alignment: .top, spacing: 9) {
                        Button(fmtMilliseconds(note.timeMs)) {
                            player.seek(to: Double(note.timeMs) / 1000)
                            anchoredMs = note.timeMs
                        }
                        .buttonStyle(SmallLinkButtonStyle())
                        .font(.system(size: 12, design: .monospaced))
                        Text(note.text)
                            .font(.system(size: 13.5))
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                        Spacer(minLength: 4)
                        Button {
                            Task {
                                deletingId = note.id
                                _ = await app.deleteSourceNote(noteId: note.id, sourceId: detail.id)
                                deletingId = nil
                            }
                        } label: {
                            Image(systemName: "trash")
                                .font(.system(size: 11))
                                .foregroundColor(.cmFaint)
                        }
                        .buttonStyle(.plain)
                        .disabled(deletingId == note.id)
                        .help("删除这条随心记")
                    }
                    .padding(.horizontal, 11)
                    .padding(.vertical, 9)
                    .background(Color(cmHex: 0xFCF8EC))
                    .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .stroke(Color(cmHex: 0xEADFC7), lineWidth: 1)
                    )
                }
            }
        }
    }

    private var transcriptSection: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 7) {
                Text("逐字稿").font(.system(size: 16, weight: .semibold))
                Text("\(detail.segments.count) 段")
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmMuted)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2)
                    .background(Color(cmHex: 0xEEEEE6))
                    .clipShape(Capsule())
                Spacer()
                Text("点时间戳：定位录音，并从这里记一笔")
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmFaint)
            }
            ForEach(detail.segments) { seg in
                HStack(alignment: .top, spacing: 10) {
                    Button(fmtMilliseconds(seg.startMs)) {
                        player.seek(to: Double(seg.startMs) / 1000)
                        anchoredMs = seg.startMs
                        composerFocused = true
                    }
                    .buttonStyle(SmallLinkButtonStyle())
                    .font(.system(size: 12, design: .monospaced))
                    Text(seg.text)
                        .font(.system(size: 13.5))
                        .lineSpacing(3)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                }
                .padding(.vertical, 7)
                Divider().overlay(Color(cmHex: 0xECECE4))
            }
        }
    }

    private func submitNote() async {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !isSaving else { return }
        let anchor = max(0, targetMs)
        isSaving = true
        let ok = await app.addSourceNote(sourceId: detail.id, timeMs: anchor, text: text)
        isSaving = false
        if ok {
            draft = ""
            anchoredMs = nil
            app.showToast("随心记已记在 \(fmtMilliseconds(anchor))")
        }
    }
}
