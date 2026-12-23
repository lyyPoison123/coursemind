import AppKit
import SwiftUI

struct SourceCardView: View {
    @EnvironmentObject var app: AppState
    let source: SourceItem

    private func openOriginal(_ att: AttachmentItem) {
        guard let root = app.state?.root, let path = att.path else { return }
        NSWorkspace.shared.open(URL(fileURLWithPath: root).appendingPathComponent(path))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top, spacing: 14) {
                VStack(alignment: .leading, spacing: 5) {
                    Text(source.title)
                        .font(.system(size: 21, weight: .semibold, design: .serif))
                        .foregroundColor(.cmInk)
                    HStack(spacing: 7) {
                        Chip(text: source.course.isEmpty ? "未分类" : source.course, bg: Color(cmHex: 0xEEF0E8), fg: Color(cmHex: 0x546357))
                        if let date = source.date, !date.isEmpty {
                            Text(date).font(.system(size: 12)).foregroundColor(.cmMuted)
                            Text("·").foregroundColor(.cmLineStrong)
                        }
                        Text(source.id).font(.system(size: 12)).foregroundColor(.cmMuted)
                        Text("·").foregroundColor(.cmLineStrong)
                        Text("\(source.attachments?.count ?? 0) 个附件").font(.system(size: 12)).foregroundColor(.cmMuted)
                    }
                }
                Spacer(minLength: 10)
                HStack(spacing: 7) {
                    Button("逐字稿 / 随心记") { Task { await app.openSource(source.id) } }
                        .buttonStyle(CMSecondaryButtonStyle(small: true))
                    Chip(text: source.isPending ? "待整合" : source.statusLabel,
                         bg: source.isPending ? .cmAmberBg : .cmMint,
                         fg: source.isPending ? .cmAmber : .cmGreen2)
                    if source.isPending {
                        Button("开始整理") {
                            Task { await app.startPreview(sourceId: source.id) }
                        }
                        .buttonStyle(CMPrimaryButtonStyle(small: true))
                    }
                    Button("＋ 课件") {
                        app.pickAttachments(ownerType: "source", ownerId: source.id)
                    }
                    .buttonStyle(CMSecondaryButtonStyle(small: true))
                }
            }

            if let atts = source.attachments, !atts.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 7) {
                        ForEach(atts) { a in
                            HStack(spacing: 6) {
                                Chip(text: a.typeLabel, bg: Color(cmHex: 0xEEF0E8), fg: Color(cmHex: 0x546357))
                                Button(a.filename) { Task { await app.openAttachmentText(a.id) } }
                                    .buttonStyle(SmallLinkButtonStyle())
                                Text("· \(a.pagesLabel)")
                                    .font(.system(size: 11.5))
                                    .foregroundColor(.cmFaint)
                                if !a.isReady {
                                    Text("未提取文字").font(.system(size: 11)).foregroundColor(.cmAmber)
                                }
                                Button("看文字") { Task { await app.openAttachmentText(a.id) } }
                                    .buttonStyle(SmallLinkButtonStyle())
                                Button("原件") { openOriginal(a) }
                                    .buttonStyle(SmallLinkButtonStyle())
                            }
                            .padding(.horizontal, 9)
                            .padding(.vertical, 4)
                            .background(Color(cmHex: 0xF4F8F4))
                            .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: 9, style: .continuous)
                                    .stroke(Color(cmHex: 0xD7E3DA), lineWidth: 1)
                            )
                        }
                    }
                }
            } else {
                Text("还没有课件；可以挂 PPT / PDF")
                    .font(.system(size: 12))
                    .foregroundColor(.cmFaint)
            }
        }
        .padding(.horizontal, 19)
        .padding(.vertical, 17)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.cmPaper)
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .stroke(Color.cmLine, lineWidth: 1)
        )
        .shadow(color: Color.black.opacity(0.05), radius: 12, x: 0, y: 6)
    }
}

struct SourcesView: View {
    @EnvironmentObject var app: AppState

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("讲次与课件")
                            .font(.system(size: 27, weight: .semibold, design: .serif))
                        Text("导入课堂录音或已转写的 .md；课件挂在讲次下，点「开始整理」时 LLM 会同时读课件和逐字稿。")
                            .font(.system(size: 13.5))
                            .foregroundColor(.cmMuted)
                    }
                    Spacer()
                    HStack(spacing: 8) {
                        Button("＋ 导入录音") { app.pickRecording() }
                            .buttonStyle(CMPrimaryButtonStyle())
                        Button("＋ 导入讲次 .md") { app.pickLectures() }
                            .buttonStyle(CMSecondaryButtonStyle())
                    }
                }

                if let sources = app.state?.sources {
                    if sources.isEmpty {
                        EmptyHint(title: "还没有讲次", detail: "点右上角导入课堂录音自动转写，或导入一个带时间戳的 .md 讲次。")
                    } else {
                        VStack(spacing: 13) {
                            ForEach(sources) { source in
                                SourceCardView(source: source)
                            }
                        }
                    }
                }

                Text("录音转写：本地 Qwen3-ASR（MLX）· 支持 WAV / M4A / MP3 / FLAC / MP4 / MOV · 课件支持 PPTX / PDF / DOCX / TXT / MD · 扫描版 PDF 暂未接 OCR。")
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmMuted)
                    .padding(.top, 4)
            }
            .padding(.horizontal, 28)
            .padding(.top, 22)
            .padding(.bottom, 36)
        }
    }
}

struct PreviewSheet: View {
    @EnvironmentObject var app: AppState
    let item: PreviewItem

    var body: some View {
        VStack(spacing: 0) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("REVIEW BEFORE APPLY")
                        .font(.system(size: 10.5, weight: .semibold))
                        .tracking(1.5)
                        .foregroundColor(.cmFaint)
                    Text("待确认的改动 · \(item.title ?? item.sourceId ?? "")")
                        .font(.system(size: 24, weight: .semibold, design: .serif))
                    if let summary = item.summary, !summary.isEmpty {
                        Text(summary)
                            .font(.system(size: 13))
                            .foregroundColor(.cmMuted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                Spacer()
                Button("关闭") { Task { await app.discardPreview() } }
                    .buttonStyle(CMGhostButtonStyle(small: true))
            }
            .padding(.horizontal, 22)
            .padding(.top, 18)
            .padding(.bottom, 12)

            ScrollView {
                Text(item.diff ?? "")
                    .font(.system(size: 12, design: .monospaced))
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(15)
            }
            .background(Color(cmHex: 0xF6F6EF))
            .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 11, style: .continuous)
                    .stroke(Color.cmLine, lineWidth: 1)
            )
            .padding(.horizontal, 22)
            .padding(.vertical, 4)

            HStack {
                Text("来源：\(item.sourceId ?? "-") · 应用后会记入知识库并生成 patch，可用 cm undo 回滚。")
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmMuted)
                Spacer()
                Button("放弃") { Task { await app.discardPreview() } }
                    .buttonStyle(CMGhostButtonStyle())
                Button("应用改动") { Task { await app.applyPreview() } }
                    .buttonStyle(CMPrimaryButtonStyle())
            }
            .padding(.horizontal, 22)
            .padding(.vertical, 15)
        }
        .frame(minWidth: 760, idealWidth: 860, maxWidth: 1000, minHeight: 480, idealHeight: 600, maxHeight: 860)
        .background(Color.cmPaper)
    }
}
