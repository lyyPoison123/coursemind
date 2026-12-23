import AppKit
import SwiftUI

struct NoteDetailSheet: View {
    @EnvironmentObject var app: AppState
    let item: NoteSheetItem

    private var note: NoteDetail { item.note }

    private func openOriginal(_ att: AttachmentItem) {
        guard let root = app.state?.root, let path = att.path else { return }
        let url = URL(fileURLWithPath: root).appendingPathComponent(path)
        NSWorkspace.shared.open(url)
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(alignment: .center) {
                Text("KNOWLEDGE CARD")
                    .font(.system(size: 10.5, weight: .semibold))
                    .tracking(1.5)
                    .foregroundColor(.cmFaint)
                Spacer()
                Button("关闭") { app.closeNoteSheet() }
                    .buttonStyle(CMGhostButtonStyle(small: true))
            }
            .padding(.horizontal, 26)
            .padding(.top, 18)
            .padding(.bottom, 10)

            Divider().overlay(Color.cmLine)

            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    HStack(spacing: 6) {
                        KindChip(kind: note.kind)
                        Chip(text: "v\(note.version)", bg: .clear, fg: .cmMuted)
                        Chip(text: note.course.isEmpty ? "未分类" : note.course, bg: Color(cmHex: 0xEEF0E8), fg: Color(cmHex: 0x546357))
                    }
                    Text(note.title)
                        .font(.system(size: 30, weight: .semibold, design: .serif))
                        .textSelection(.enabled)
                    Text(note.summary)
                        .font(.system(size: 13.5))
                        .foregroundColor(.cmMuted)
                    HStack {
                        Button("＋ 给这张卡挂附件") {
                            app.pickAttachments(ownerType: "note", ownerId: note.id)
                        }
                        .buttonStyle(CMSecondaryButtonStyle(small: true))
                        Spacer()
                    }

                    Divider().overlay(Color.cmLine)

                    MathMarkdownBlock(markdown: note.body, fontSize: 14.5)

                    sectionTitle("证据", count: note.evidence.count)
                    if note.evidence.isEmpty {
                        Text("还没有证据。").font(.system(size: 13)).foregroundColor(.cmFaint)
                    } else {
                        VStack(alignment: .leading, spacing: 9) {
                            ForEach(note.evidence) { e in
                                evidenceRow(e)
                            }
                        }
                    }

                    if let outs = note.linksOut, !outs.isEmpty || (note.linksIn?.isEmpty == false) {
                        sectionTitle("相关", count: (note.linksOut?.count ?? 0) + (note.linksIn?.count ?? 0))
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(outs) { link in
                                HStack(spacing: 7) {
                                    Text("→").foregroundColor(.cmFaint)
                                    Text(link.toTitle ?? link.to)
                                    if let rel = link.relation { Chip(text: rel, bg: Color(cmHex: 0xEEEEE6), fg: .cmMuted) }
                                }
                                .font(.system(size: 13))
                            }
                            ForEach(note.linksIn ?? []) { link in
                                HStack(spacing: 7) {
                                    Text("←").foregroundColor(.cmFaint)
                                    Text(link.fromTitle ?? link.from)
                                    if let rel = link.relation { Chip(text: rel, bg: Color(cmHex: 0xEEEEE6), fg: .cmMuted) }
                                }
                                .font(.system(size: 13))
                            }
                        }
                    }

                    if let conflicts = note.conflicts, !conflicts.isEmpty {
                        sectionTitle("冲突待确认", count: conflicts.count)
                        VStack(alignment: .leading, spacing: 8) {
                            ForEach(conflicts) { c in
                                VStack(alignment: .leading, spacing: 3) {
                                    Text("A：\(c.claimA)").fixedSize(horizontal: false, vertical: true)
                                    Text("B：\(c.claimB)").fixedSize(horizontal: false, vertical: true)
                                    if let r = c.reason, !r.isEmpty { Text(r).foregroundColor(.cmMuted) }
                                }
                                .font(.system(size: 13))
                                .padding(11)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .background(Color(cmHex: 0xFDF4E9))
                                .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
                                .overlay(
                                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                                        .stroke(Color(cmHex: 0xEED7B7), lineWidth: 1)
                                )
                            }
                        }
                    }

                    if let qs = note.openQuestions, !qs.isEmpty {
                        sectionTitle("仍待解决", count: qs.count)
                        VStack(alignment: .leading, spacing: 5) {
                            ForEach(qs) { q in
                                Text("Q\(q.id) · \(q.text)")
                                    .font(.system(size: 13))
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }

                    sectionTitle("附件", count: note.attachments?.count ?? 0)
                    if let atts = note.attachments, !atts.isEmpty {
                        VStack(alignment: .leading, spacing: 7) {
                            ForEach(atts) { a in
                                HStack(spacing: 8) {
                                    Chip(text: a.typeLabel, bg: Color(cmHex: 0xEEF0E8), fg: Color(cmHex: 0x546357))
                                    Text(a.filename)
                                        .font(.system(size: 13, weight: .medium))
                                        .lineLimit(1)
                                    Text("· \(a.pagesLabel) · \(a.blockCount ?? 0) 块\(a.isReady ? "" : " · 未提取文字")")
                                        .font(.system(size: 11.5))
                                        .foregroundColor(.cmFaint)
                                    Spacer(minLength: 5)
                                    Button("看文字") { Task { await app.openAttachmentText(a.id) } }
                                        .buttonStyle(SmallLinkButtonStyle())
                                    Button("原件") { openOriginal(a) }
                                        .buttonStyle(SmallLinkButtonStyle())
                                }
                                .padding(.horizontal, 11)
                                .padding(.vertical, 8)
                                .background(Color(cmHex: 0xFBFAF4))
                                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                                .overlay(
                                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                                        .stroke(Color.cmLine, lineWidth: 1)
                                )
                            }
                        }
                    } else {
                        Text("这张卡还没有附件。").font(.system(size: 13)).foregroundColor(.cmFaint)
                    }

                    Text("更新于 \(shortestDate(note.updatedAt)) · 正文和证据由 LLM 整合；可在命令行用 cm undo 回滚最近改动。")
                        .font(.system(size: 11.5))
                        .foregroundColor(.cmFaint)
                        .padding(.top, 8)
                }
                .padding(.horizontal, 26)
                .padding(.top, 18)
                .padding(.bottom, 28)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .frame(minWidth: 660, idealWidth: 720, maxWidth: 940, minHeight: 520, idealHeight: 720, maxHeight: 920)
        .background(Color.cmPaper)
    }

    @ViewBuilder
    private func evidenceRow(_ e: EvidenceItem) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 6) {
                Chip(
                    text: e.isSlide ? "课件" : "逐字稿",
                    bg: e.isSlide ? .cmBlueBg : Color(cmHex: 0xF0EEE7),
                    fg: e.isSlide ? .cmBlue : Color(cmHex: 0x5B584C)
                )
                Text(e.locationLabel)
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmFaint)
                    .fontDesign(.monospaced)
            }
            Text("“\(e.quote)”")
                .font(.system(size: 13))
                .foregroundColor(Color(cmHex: 0x415046))
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(cmHex: 0xFAF9F3))
        .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 11, style: .continuous)
                .stroke(Color(cmHex: 0xE8E9E0), lineWidth: 1)
        )
    }

    private func sectionTitle(_ title: String, count: Int) -> some View {
        HStack(spacing: 7) {
            Text(title).font(.system(size: 16, weight: .semibold))
            Text("\(count)")
                .font(.system(size: 11.5))
                .foregroundColor(.cmMuted)
                .padding(.horizontal, 7)
                .padding(.vertical, 2)
                .background(Color(cmHex: 0xEEEEE6))
                .clipShape(Capsule())
        }
        .padding(.top, 8)
    }
}

struct AttachmentTextSheet: View {
    @EnvironmentObject var app: AppState
    let item: AttachmentSheetItem

    var body: some View {
        VStack(spacing: 0) {
            HStack(alignment: .center) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("COURSEWARE TEXT")
                        .font(.system(size: 10.5, weight: .semibold))
                        .tracking(1.5)
                        .foregroundColor(.cmFaint)
                    Text(item.title)
                        .font(.system(size: 23, weight: .semibold, design: .serif))
                }
                Spacer()
                Button("关闭") { app.attachmentSheet = nil }
                    .buttonStyle(CMGhostButtonStyle(small: true))
            }
            .padding(.horizontal, 24)
            .padding(.top, 18)
            .padding(.bottom, 8)
            Text(item.summary)
                .font(.system(size: 12.5))
                .foregroundColor(.cmMuted)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 24)
                .padding(.bottom, 12)
            Divider().overlay(Color.cmLine)
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    if item.blocks.isEmpty {
                        Text("没有可展示的文字。").foregroundColor(.cmFaint).padding(20)
                    }
                    ForEach(item.blocks, id: \.seq) { b in
                        VStack(alignment: .leading, spacing: 6) {
                            Text(b.locator)
                                .font(.system(size: 11))
                                .foregroundColor(.cmFaint)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 2)
                                .background(Color(cmHex: 0xECEEE5))
                                .clipShape(RoundedRectangle(cornerRadius: 5, style: .continuous))
                            Text(b.text)
                                .font(.system(size: 13.5))
                                .lineSpacing(3)
                                .textSelection(.enabled)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .padding(.vertical, 11)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        if b.seq != item.blocks.last?.seq { Divider().overlay(Color(cmHex: 0xE6E8DF)) }
                    }
                }
                .padding(.horizontal, 24)
                .padding(.vertical, 6)
            }
            HStack {
                Text("这是交给 LLM 的文字提取结果（按页 / 幻灯片定位）。")
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmMuted)
                Spacer()
            }
            .padding(.horizontal, 24)
            .padding(.vertical, 12)
            .background(Color.cmSoft)
        }
        .frame(minWidth: 650, idealWidth: 720, maxWidth: 900, minHeight: 480, idealHeight: 660, maxHeight: 880)
        .background(Color.cmPaper)
    }
}
