import AppKit
import SwiftUI

struct BrandMark: View {
    var size: CGFloat = 52
    var body: some View {
        Text("cm")
            .font(.system(size: size * 0.45, weight: .regular, design: .serif))
            .foregroundColor(Color.cmPaper)
            .frame(width: size, height: size)
            .background(Color.cmGreen)
            .clipShape(RoundedRectangle(cornerRadius: size * 0.28, style: .continuous))
    }
}

struct StatBox: View {
    let num: Int
    let label: String
    var accent = false

    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text("\(num)")
                .font(.system(size: 19, weight: .bold))
                .foregroundColor(accent ? .cmAmber : .cmInk)
            Text(label)
                .font(.system(size: 11))
                .foregroundColor(.cmMuted)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 6)
        .frame(minWidth: 68, alignment: .leading)
        .background(Color.cmPaper.opacity(0.62))
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .stroke(Color.cmLine, lineWidth: 1)
        )
    }
}

struct HeaderView: View {
    @EnvironmentObject var app: AppState

    var body: some View {
        HStack(alignment: .bottom, spacing: 18) {
            HStack(alignment: .center, spacing: 14) {
                BrandMark(size: 52)
                VStack(alignment: .leading, spacing: 2) {
                    Text("COURSEMIND · LOCAL STUDY BASE")
                        .font(.system(size: 10.5, weight: .semibold))
                        .tracking(1.6)
                        .foregroundColor(.cmFaint)
                    Text("课堂知识库")
                        .font(.system(size: 34, weight: .semibold, design: .serif))
                        .foregroundColor(.cmInk)
                }
            }
            Spacer(minLength: 10)
            if let st = app.state?.stats {
                HStack(spacing: 8) {
                    StatBox(num: st.notes, label: "知识卡片")
                    StatBox(num: st.sources, label: "讲次")
                    StatBox(num: st.sourcesPending, label: "待整合", accent: st.sourcesPending > 0)
                    StatBox(num: st.attachments, label: "课件附件")
                    StatBox(num: st.questionsOpen, label: "待答问题")
                }
            }
        }
        .padding(.top, 24)
        .padding(.bottom, 17)
    }
}

struct TabBar: View {
    @EnvironmentObject var app: AppState

    private func count(for tab: AppTab) -> Int? {
        guard let st = app.state?.stats else { return nil }
        switch tab {
        case .notes: return st.notes
        case .sources: return st.sources
        case .ask: return nil
        }
    }

    private func pending(for tab: AppTab) -> Int {
        guard tab == .sources, let st = app.state?.stats else { return 0 }
        return st.sourcesPending
    }

    var body: some View {
        HStack(spacing: 4) {
            ForEach(AppTab.allCases) { tab in
                Button {
                    app.tab = tab
                } label: {
                    VStack(spacing: 6) {
                        HStack(spacing: 6) {
                            Text(tab.title)
                                .font(.system(size: 15, weight: app.tab == tab ? .semibold : .regular))
                            if let c = count(for: tab), c > 0 {
                                Text("\(c)")
                                    .font(.system(size: 11, weight: .medium))
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 1)
                                    .background(Color.cmMint)
                                    .foregroundColor(.cmGreen)
                                    .clipShape(Capsule())
                            }
                            if pending(for: tab) > 0 {
                                Text("待整合 \(pending(for: tab))")
                                    .font(.system(size: 10.5, weight: .medium))
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 1)
                                    .background(Color.cmAmberBg)
                                    .foregroundColor(.cmAmber)
                                    .clipShape(Capsule())
                            }
                        }
                        .foregroundColor(app.tab == tab ? .cmInk : .cmMuted)
                        .padding(.horizontal, 14)
                        .padding(.top, 10)

                        Rectangle()
                            .fill(app.tab == tab ? Color.cmGreen : Color.clear)
                            .frame(height: 3)
                            .clipShape(Capsule())
                    }
                }
                .buttonStyle(.plain)
            }
            Spacer()
            if let state = app.state {
                Text(state.provider == "mlx" ? "本地 Qwen3-4B · MLX" : "\(state.provider) · \(state.model)")
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmFaint)
                    .lineLimit(1)
                    .help(state.model)
            }
        }
        .padding(.bottom, 0)
        .overlay(
            Rectangle()
                .fill(Color.cmLine)
                .frame(height: 1),
            alignment: .bottom
        )
    }
}

struct ToastBubble: View {
    let message: ToastMessage
    var body: some View {
        Text(message.text)
            .font(.system(size: 13))
            .foregroundColor(Color(cmHex: 0xF8F8F1))
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .background(message.isError ? Color(cmHex: 0x6E2F28) : Color(cmHex: 0x1F3026))
            .clipShape(RoundedRectangle(cornerRadius: 11, style: .continuous))
            .shadow(color: Color.black.opacity(0.25), radius: 16, x: 0, y: 8)
            .padding(22)
    }
}

struct BusyOverlay: View {
    let message: String
    var body: some View {
        ZStack {
            Color.cmBg.opacity(0.82)
                .ignoresSafeArea()
            VStack(spacing: 12) {
                ProgressView().controlSize(.large)
                Text(message)
                    .font(.system(size: 14, weight: .medium))
                    .multilineTextAlignment(.center)
                    .foregroundColor(.cmInk)
                Text("本地模型思考需要一点时间，请保持这个窗口打开。")
                    .font(.system(size: 11.5))
                    .foregroundColor(.cmMuted)
            }
            .padding(.horizontal, 30)
            .padding(.vertical, 24)
            .background(Color.cmPaper)
            .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 18, style: .continuous)
                    .stroke(Color.cmLine, lineWidth: 1)
            )
            .shadow(color: Color.black.opacity(0.12), radius: 20, x: 0, y: 10)
        }
    }
}

struct BootView: View {
    @EnvironmentObject var app: AppState

    var body: some View {
        ZStack {
            Color.cmBg.ignoresSafeArea()
            VStack(spacing: 15) {
                BrandMark(size: 58)
                Text("课堂知识库")
                    .font(.system(size: 30, weight: .semibold, design: .serif))
                    .foregroundColor(.cmInk)
                if let err = app.bootError {
                    ErrorBanner(message: err)
                        .frame(maxWidth: 520)
                    Button("重试") {
                        Task { await app.retryBoot() }
                    }
                    .buttonStyle(CMPrimaryButtonStyle())
                } else {
                    ProgressView()
                    Text("正在启动本地服务…")
                        .font(.system(size: 13))
                        .foregroundColor(.cmMuted)
                }
            }
            .padding(40)
        }
    }
}

struct RootView: View {
    @EnvironmentObject var app: AppState

    var body: some View {
        ZStack(alignment: .bottomTrailing) {
            Color.cmBg.ignoresSafeArea()

            if app.state == nil {
                BootView()
            } else {
                VStack(spacing: 0) {
                    HeaderView()
                        .padding(.horizontal, 28)
                    TabBar()
                        .padding(.horizontal, 22)
                    Group {
                        switch app.tab {
                        case .notes: NotesView()
                        case .sources: SourcesView()
                        case .ask: AskView()
                        }
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
                }
                .frame(maxWidth: 1180, alignment: .top)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
            }

            if let toast = app.toast {
                ToastBubble(message: toast)
                    .transition(.opacity.combined(with: .move(edge: .bottom)))
                    .animation(.easeOut(duration: 0.16), value: app.toast)
            }

            if let busy = app.busyMessage {
                BusyOverlay(message: busy)
                    .transition(.opacity)
                    .zIndex(50)
            }
        }
        .tint(.cmGreen)
        .task {
            await app.boot()
            if let tab = LaunchOptions.tab { app.tab = tab }
            if let id = LaunchOptions.openNoteId { await app.openNote(id) }
            if let id = LaunchOptions.openAttachmentTextId { await app.openAttachmentText(id) }
            if let q = LaunchOptions.askQuestion { await app.ask(q) }
            if let sid = LaunchOptions.previewSourceId { await app.startPreview(sourceId: sid) }
            if let path = LaunchOptions.transcriptionSetupPath {
                app.presentTranscriptionSetup(for: URL(fileURLWithPath: path))
            }
            if let id = LaunchOptions.sourceDetailId { await app.openSource(id) }
            scheduleSnapshotIfRequested()
        }
        .sheet(item: $app.noteSheet) { item in
            NoteDetailSheet(item: item).environmentObject(app)
        }
        .sheet(item: $app.preview) { item in
            PreviewSheet(item: item).environmentObject(app)
        }
        .sheet(item: $app.attachmentSheet) { item in
            AttachmentTextSheet(item: item).environmentObject(app)
        }
        .sheet(item: $app.transcriptionSetup) { item in
            TranscriptionSheet(item: item).environmentObject(app)
        }
        .sheet(item: $app.sourceSheet) { item in
            SourceDetailSheet(item: item).environmentObject(app)
        }
    }
}


@MainActor
private func scheduleSnapshotIfRequested() {
    guard let path = LaunchOptions.snapshotPath else { return }
    DispatchQueue.main.asyncAfter(deadline: .now() + 2.2) {
        let visible = NSApp.windows.filter { $0.isVisible && $0.contentView != nil }
        let window = visible.last ?? visible.first
        guard let window, let view = window.contentView else { return }
        window.contentView?.layoutSubtreeIfNeeded()
        let bounds = view.bounds
        guard bounds.width > 0, bounds.height > 0,
              let rep = view.bitmapImageRepForCachingDisplay(in: bounds) else { return }
        view.cacheDisplay(in: bounds, to: rep)
        if let data = rep.representation(using: .png, properties: [:]) {
            try? data.write(to: URL(fileURLWithPath: path))
        }
        let titles = visible.map { "\($0.title) | \(Int($0.frame.width))x\(Int($0.frame.height))" }.joined(separator: "\n")
        try? titles.write(toFile: path + ".windows.txt", atomically: true, encoding: .utf8)
        if LaunchOptions.exitAfterSnapshot {
            LocalServer.shared.stopIfOwned()
            exit(0)
        }
    }
}
