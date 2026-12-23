import SwiftUI

private func inlineAttributed(_ text: String) -> AttributedString {
    let options = AttributedString.MarkdownParsingOptions(interpretedSyntax: .inlineOnlyPreservingWhitespace)
    return (try? AttributedString(markdown: text, options: options)) ?? AttributedString(text)
}

struct MarkdownContentView: View {
    let text: String
    var fontSize: CGFloat = 14

    private var lines: [String] {
        text.replacingOccurrences(of: "\r\n", with: "\n").components(separatedBy: "\n")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            ForEach(Array(lines.indices), id: \.self) { i in
                row(lines[i])
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private func row(_ raw: String) -> some View {
        let line = raw.trimmingCharacters(in: .whitespaces)
        if line.isEmpty {
            Spacer().frame(height: 2)
        } else if line.hasPrefix("# ") {
            Text(inlineAttributed(String(line.dropFirst(2))))
                .font(.system(size: fontSize + 9, weight: .semibold, design: .serif))
                .padding(.top, 8)
                .fixedSize(horizontal: false, vertical: true)
        } else if line.hasPrefix("## ") {
            Text(inlineAttributed(String(line.dropFirst(3))))
                .font(.system(size: fontSize + 5, weight: .semibold, design: .serif))
                .padding(.top, 10)
                .fixedSize(horizontal: false, vertical: true)
        } else if line.hasPrefix("### ") {
            Text(inlineAttributed(String(line.dropFirst(4))))
                .font(.system(size: fontSize + 2, weight: .semibold))
                .padding(.top, 7)
                .fixedSize(horizontal: false, vertical: true)
        } else if line.hasPrefix("- ") || line.hasPrefix("* ") {
            HStack(alignment: .top, spacing: 7) {
                Text("•").font(.system(size: fontSize)).foregroundColor(.cmFaint)
                Text(inlineAttributed(String(line.dropFirst(2))))
                    .font(.system(size: fontSize))
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.leading, 2)
        } else if line.hasPrefix("&gt; ") {
            Text(inlineAttributed(String(line.dropFirst(5))))
                .font(.system(size: fontSize))
                .foregroundColor(.cmMuted)
                .padding(.leading, 12)
                .fixedSize(horizontal: false, vertical: true)
        } else if line.hasPrefix("$$") && line.hasSuffix("$$") && line.count > 4 {
            Text(line)
                .font(.system(size: fontSize + 1, design: .serif))
                .padding(.horizontal, 11)
                .padding(.vertical, 8)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.cmSoft)
                .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
                .textSelection(.enabled)
        } else if line == "---" {
            Divider().padding(.vertical, 5)
        } else {
            Text(inlineAttributed(line))
                .font(.system(size: fontSize))
                .lineSpacing(3)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct ErrorBanner: View {
    let message: String
    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            Image(systemName: "exclamationmark.triangle")
            Text(message).textSelection(.enabled)
            Spacer(minLength: 0)
        }
        .font(.system(size: 12.5))
        .foregroundColor(.cmRose)
        .padding(11)
        .background(Color.cmRoseBg)
        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
    }
}
