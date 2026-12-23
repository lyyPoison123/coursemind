import Foundation
import SwiftUI

struct TranscriptionSheet: View {
    @EnvironmentObject var app: AppState
    let item: TranscriptionSetupItem

    @State private var title: String
    @State private var course: String
    @State private var dateText: String

    init(item: TranscriptionSetupItem) {
        self.item = item
        _title = State(initialValue: item.defaultTitle)
        _course = State(initialValue: item.defaultCourse)
        _dateText = State(initialValue: item.defaultDate)
    }

    private var canStart: Bool {
        !title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && app.busyMessage == nil
    }

    private var fileInfo: String {
        let size = (try? item.url.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
        return ByteCountFormatter.string(fromByteCount: Int64(size), countStyle: .file)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("RECORDING → TRANSCRIPT")
                    .font(.system(size: 10.5, weight: .semibold))
                    .tracking(1.5)
                    .foregroundColor(.cmFaint)
                Spacer()
                Button("取消") { app.transcriptionSetup = nil }
                    .buttonStyle(CMGhostButtonStyle(small: true))
            }

            Text("导入课堂录音")
                .font(.system(size: 27, weight: .semibold, design: .serif))
                .foregroundColor(.cmInk)

            HStack(spacing: 10) {
                Image(systemName: "waveform")
                    .font(.system(size: 17))
                    .foregroundColor(.cmGreen)
                    .frame(width: 32, height: 32)
                    .background(Color.cmMint)
                    .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.url.lastPathComponent)
                        .font(.system(size: 13.5, weight: .medium))
                        .lineLimit(1)
                    Text("\(fileInfo) · 本地转写 · 转写后进入「待整合」")
                        .font(.system(size: 11.5))
                        .foregroundColor(.cmMuted)
                }
            }
            .padding(11)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.cmSoft)
            .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))

            field("讲次标题", text: $title, placeholder: "例如：第16讲 定积分的应用")
            HStack(alignment: .top, spacing: 12) {
                field("课程", text: $course, placeholder: "未分类")
                field("日期（YYYY-MM-DD）", text: $dateText, placeholder: "2026-12-23")
                    .frame(width: 180)
            }

            HStack(alignment: .top, spacing: 7) {
                Image(systemName: "lock.shield")
                    .foregroundColor(.cmGreen2)
                Text("录音只在本机用 Qwen3-ASR 转写，不会上传。首次使用会下载模型，长录音可能需要几分钟。支持 WAV / M4A / MP3 / FLAC / MP4 / MOV。")
                    .font(.system(size: 12))
                    .foregroundColor(.cmMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }

            HStack {
                Spacer()
                Button("开始转写") {
                    let t = title.trimmingCharacters(in: .whitespacesAndNewlines)
                    let c = course.trimmingCharacters(in: .whitespacesAndNewlines)
                    let d = dateText.trimmingCharacters(in: .whitespacesAndNewlines)
                    app.transcriptionSetup = nil
                    Task { await app.startTranscription(url: item.url, title: t, course: c, date: d) }
                }
                .buttonStyle(CMPrimaryButtonStyle())
                .disabled(!canStart)
            }
        }
        .padding(26)
        .frame(width: 560)
        .background(Color.cmPaper)
    }

    private func field(_ label: String, text: Binding<String>, placeholder: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(label)
                .font(.system(size: 12, weight: .medium))
                .foregroundColor(.cmMuted)
            TextField(placeholder, text: text)
                .textFieldStyle(.plain)
                .font(.system(size: 14))
                .padding(.horizontal, 11)
                .padding(.vertical, 8)
                .background(Color.cmPaper)
                .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 9, style: .continuous)
                        .stroke(Color.cmLineStrong, lineWidth: 1)
                )
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
