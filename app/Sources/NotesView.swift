import SwiftUI

struct NoteCardView: View {
    let note: NoteSummary
    @EnvironmentObject var app: AppState
    @State private var hovering = false

    var body: some View {
        Button {
            Task { await app.openNote(note.id) }
        } label: {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    KindChip(kind: note.kind)
                    Spacer()
                    Chip(text: "v\(note.version)", bg: .clear, fg: .cmMuted)
                        .overlay(
                            RoundedRectangle(cornerRadius: 7, style: .continuous)
                                .stroke(Color.cmLine, lineWidth: 1)
                        )
                }
                Text(note.title)
                    .font(.system(size: 20, weight: .semibold, design: .serif))
                    .foregroundColor(.cmInk)
                    .multilineTextAlignment(.leading)
                    .lineLimit(2)
                Text(note.summary)
                    .font(.system(size: 13))
                    .foregroundColor(Color(cmHex: 0x536158))
                    .lineSpacing(2)
                    .lineLimit(3)
                    .multilineTextAlignment(.leading)
                Spacer(minLength: 2)
                Rectangle().fill(Color(cmHex: 0xEEEEE6)).frame(height: 1)
                HStack {
                    Text("\(note.evidenceCount ?? 0) 条证据" + ((note.attachments?.isEmpty == false) ? " · \(note.attachments?.count ?? 0) 个附件" : ""))
                    Spacer()
                    Text(shortestDate(note.updatedAt))
                }
                .font(.system(size: 11.5))
                .foregroundColor(.cmFaint)
            }
            .padding(18)
            .frame(maxWidth: .infinity, minHeight: 168, alignment: .topLeading)
            .background(Color.cmPaper)
            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .stroke(hovering ? Color(cmHex: 0xB8CBBD) : Color.cmLine, lineWidth: 1)
            )
            .shadow(color: Color.black.opacity(hovering ? 0.10 : 0.05), radius: hovering ? 18 : 12, x: 0, y: hovering ? 9 : 6)
            .offset(y: hovering ? -2 : 0)
        }
        .buttonStyle(.plain)
        .onHover { hovering = $0 }
        .animation(.easeOut(duration: 0.14), value: hovering)
        .help("点开看正文、证据和链接")
    }
}

struct SoftPanel<Content: View>: View {
    let title: String
    let count: Int
    @ViewBuilder let content: () -> Content

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(title).font(.system(size: 16, weight: .semibold))
                Spacer()
                Text("\(count)")
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmMuted)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2)
                    .background(Color(cmHex: 0xEEEEE6))
                    .clipShape(Capsule())
            }
            content()
        }
        .padding(.horizontal, 18)
        .padding(.vertical, 16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.cmPaper.opacity(0.66))
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .stroke(Color.cmLine, lineWidth: 1)
        )
    }
}

struct NotesView: View {
    @EnvironmentObject var app: AppState
    private let columns = [GridItem(.adaptive(minimum: 258), spacing: 15, alignment: .top)]

    private func patchStatus(_ s: String) -> String {
        switch s {
        case "applied": return "已应用"
        case "undone": return "已撤销"
        default: return s
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("知识卡片")
                            .font(.system(size: 27, weight: .semibold, design: .serif))
                        Text("LLM 每次读完新讲次后改写、合并、连接出来的活知识。点一张卡看它的证据。")
                            .font(.system(size: 13.5))
                            .foregroundColor(.cmMuted)
                    }
                    Spacer()
                    Button("刷新") { Task { await app.refresh() } }
                        .buttonStyle(CMGhostButtonStyle(small: true))
                }

                if let notes = app.state?.notes {
                    if notes.isEmpty {
                        EmptyHint(title: "还没有知识卡片",
                                  detail: "去「讲次与课件」导入一节逐字稿；也可以先挂好 PPT / PDF。")
                    } else {
                        LazyVGrid(columns: columns, alignment: .leading, spacing: 15) {
                            ForEach(notes) { note in
                                NoteCardView(note: note)
                            }
                        }
                    }
                }

                if let state = app.state {
                    HStack(alignment: .top, spacing: 16) {
                        SoftPanel(title: "仍待解决", count: state.questions.count) {
                            if state.questions.isEmpty {
                                Text("目前没有问题。")
                                    .font(.system(size: 13))
                                    .foregroundColor(.cmFaint)
                            } else {
                                VStack(alignment: .leading, spacing: 9) {
                                    ForEach(Array(state.questions.prefix(5))) { q in
                                        VStack(alignment: .leading, spacing: 2) {
                                            Text(q.text)
                                                .font(.system(size: 13))
                                                .fixedSize(horizontal: false, vertical: true)
                                            Text((q.noteTitle.map { $0 + " · " } ?? "") + (q.origin ?? "assistant"))
                                                .font(.system(size: 11.5))
                                                .foregroundColor(.cmFaint)
                                        }
                                    }
                                }
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .top)

                        SoftPanel(title: "最近改动", count: state.patches.count) {
                            if state.patches.isEmpty {
                                Text("还没有改动。")
                                    .font(.system(size: 13))
                                    .foregroundColor(.cmFaint)
                            } else {
                                VStack(alignment: .leading, spacing: 10) {
                                    ForEach(Array(state.patches.prefix(4))) { p in
                                        VStack(alignment: .leading, spacing: 2) {
                                            Text(p.summary.isEmpty ? "（无说明）" : p.summary)
                                                .font(.system(size: 13))
                                                .fixedSize(horizontal: false, vertical: true)
                                            Text("#\(p.id) · \(patchStatus(p.status)) · \(shortestDate(p.appliedAt ?? p.createdAt))" + ((p.ops?.isEmpty == false) ? " · \((p.ops ?? []).joined(separator: " / "))" : ""))
                                                .font(.system(size: 11.5))
                                                .foregroundColor(.cmFaint)
                                        }
                                    }
                                }
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .top)
                    }
                }
            }
            .padding(.horizontal, 28)
            .padding(.top, 22)
            .padding(.bottom, 36)
        }
    }
}

struct EmptyHint: View {
    let title: String
    let detail: String
    var body: some View {
        VStack(spacing: 5) {
            Text(title).font(.system(size: 17, weight: .semibold)).foregroundColor(.cmInk)
            Text(detail).font(.system(size: 13)).foregroundColor(.cmMuted)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 42)
        .padding(.horizontal, 20)
        .background(Color.cmPaper.opacity(0.58))
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .strokeBorder(style: StrokeStyle(lineWidth: 1, dash: [5]))
                .foregroundColor(.cmLineStrong)
        )
    }
}
