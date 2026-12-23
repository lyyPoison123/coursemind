import SwiftUI

struct ChatBubbleView: View {
    let message: ChatMessage
    var body: some View {
        if message.role == "user" {
            HStack {
                Spacer(minLength: 90)
                Text(message.text)
                    .font(.system(size: 14))
                    .foregroundColor(Color(cmHex: 0xFEFDF8))
                    .padding(.horizontal, 15)
                    .padding(.vertical, 11)
                    .background(Color.cmGreen)
                    .clipShape(RoundedRectangle(cornerRadius: 15, style: .continuous))
                    .textSelection(.enabled)
            }
        } else {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 6) {
                    if message.isError {
                        Text(message.text)
                            .font(.system(size: 14))
                            .foregroundColor(.cmRose)
                    } else {
                        MathMarkdownBlock(markdown: message.text, fontSize: 14)
                    }
                    let tools = message.tools.filter { !["answer", "propose_patches"].contains($0) }
                    if !tools.isEmpty {
                        HStack(spacing: 5) {
                            Text("工具：")
                                .font(.system(size: 11.5))
                                .foregroundColor(.cmFaint)
                            ForEach(Array(tools.indices), id: \.self) { i in
                                Text(tools[i])
                                    .font(.system(size: 11))
                                    .foregroundColor(.cmMuted)
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(Color(cmHex: 0xF0F0E8))
                                    .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                            }
                        }
                    }
                    if !message.added.isEmpty {
                        Text("已记下知识缺口：" + message.added.joined(separator: "；"))
                            .font(.system(size: 11.5))
                            .foregroundColor(.cmMuted)
                    }
                }
                .padding(.horizontal, 15)
                .padding(.vertical, 11)
                .background(Color.cmPaper)
                .clipShape(RoundedRectangle(cornerRadius: 15, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 15, style: .continuous)
                        .stroke(Color.cmLine, lineWidth: 1)
                )
                .shadow(color: Color.black.opacity(0.05), radius: 10, x: 0, y: 5)
                Spacer(minLength: 55)
            }
        }
    }
}

struct AskView: View {
    @EnvironmentObject var app: AppState
    @State private var draft = ""

    private let suggestions = [
        "圆盘法是怎么用定积分求旋转体体积的？",
        "课件里关于绕 y 轴旋转的易错提醒是什么？",
        "旋转体侧面积怎么求？",
    ]

    private func submit() {
        let q = draft
        draft = ""
        Task { await app.ask(q) }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("问知识库")
                        .font(.system(size: 27, weight: .semibold, design: .serif))
                    Text("助手只会根据已经整合过的卡片和原文回答，并把没有覆盖到的问题记下来。")
                        .font(.system(size: 13.5))
                        .foregroundColor(.cmMuted)
                }
                Spacer()
            }
            .padding(.horizontal, 28)
            .padding(.top, 22)
            .padding(.bottom, 12)

            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        if app.chat.isEmpty {
                            VStack(alignment: .leading, spacing: 6) {
                                Text("从一个课堂问题开始。")
                                    .font(.system(size: 21, weight: .semibold, design: .serif))
                                Text("助手会先搜卡片，再读证据（逐字稿或课件），然后带引用地回答；答不出的会进「仍待解决」。")
                                    .font(.system(size: 13.5))
                                    .foregroundColor(.cmMuted)
                            }
                            .padding(.vertical, 18)
                        }
                        ForEach(app.chat) { msg in
                            ChatBubbleView(message: msg)
                        }
                        if app.isAsking {
                            HStack(spacing: 8) {
                                ProgressView().controlSize(.small)
                                Text("正在读知识库、找证据……")
                                    .font(.system(size: 13))
                                    .foregroundColor(.cmMuted)
                            }
                            .padding(.vertical, 5)
                        }
                        Color.clear.frame(height: 1).id("chat-bottom")
                    }
                    .padding(.horizontal, 28)
                    .padding(.bottom, 14)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .onChange(of: app.chat.count) { _, _ in
                    withAnimation { proxy.scrollTo("chat-bottom", anchor: .bottom) }
                }
                .onChange(of: app.isAsking) { _, _ in
                    withAnimation { proxy.scrollTo("chat-bottom", anchor: .bottom) }
                }

                VStack(spacing: 10) {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 8) {
                            ForEach(Array(suggestions.indices), id: \.self) { i in
                                Button(suggestions[i]) {
                                    Task { await app.ask(suggestions[i]) }
                                }
                                .buttonStyle(CMGhostButtonStyle(small: true))
                                .disabled(app.isAsking)
                            }
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)

                    HStack(alignment: .bottom, spacing: 9) {
                        TextField("问一个关于课堂内容的问题……", text: $draft, axis: .vertical)
                            .textFieldStyle(.plain)
                            .lineLimit(1...4)
                            .font(.system(size: 14))
                            .padding(.horizontal, 13)
                            .padding(.vertical, 10)
                            .background(Color.cmPaper)
                            .clipShape(RoundedRectangle(cornerRadius: 13, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: 13, style: .continuous)
                                    .stroke(Color.cmLineStrong, lineWidth: 1)
                            )
                            .onSubmit { submit() }
                            .disabled(app.isAsking)
                        Button("提问") { submit() }
                            .buttonStyle(CMPrimaryButtonStyle())
                            .disabled(app.isAsking || draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    }
                    Text("首次提问会加载本地模型，可能要等一会儿。回答中的引用来自卡片与原始证据。")
                        .font(.system(size: 11.5))
                        .foregroundColor(.cmMuted)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.horizontal, 28)
                .padding(.bottom, 16)
                .padding(.top, 8)
                .background(Color.cmBg.opacity(0.96))
            }
        }
    }
}
