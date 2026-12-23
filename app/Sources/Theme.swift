import SwiftUI

extension Color {
    init(cmHex hex: UInt32, opacity: Double = 1) {
        self.init(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255.0,
            green: Double((hex >> 8) & 0xFF) / 255.0,
            blue: Double(hex & 0xFF) / 255.0,
            opacity: opacity
        )
    }

    static let cmBg = Color(cmHex: 0xF5F5EF)
    static let cmPaper = Color(cmHex: 0xFFFDF8)
    static let cmInk = Color(cmHex: 0x1E2A23)
    static let cmMuted = Color(cmHex: 0x69766D)
    static let cmFaint = Color(cmHex: 0x8A958C)
    static let cmLine = Color(cmHex: 0xE2E5DC)
    static let cmLineStrong = Color(cmHex: 0xCFD6CB)
    static let cmGreen = Color(cmHex: 0x245C44)
    static let cmGreen2 = Color(cmHex: 0x3F7F61)
    static let cmMint = Color(cmHex: 0xE8F1EB)
    static let cmAmber = Color(cmHex: 0x9A631B)
    static let cmAmberBg = Color(cmHex: 0xFBF0DB)
    static let cmBlue = Color(cmHex: 0x2C5E89)
    static let cmBlueBg = Color(cmHex: 0xE9F1FA)
    static let cmRose = Color(cmHex: 0x9C4D43)
    static let cmRoseBg = Color(cmHex: 0xF9EAE6)
    static let cmSoft = Color(cmHex: 0xF6F6EF)
}

func kindLabel(_ kind: String) -> String {
    let map = [
        "concept": "概念", "method": "方法", "example": "例题", "overview": "总览",
        "question": "问题", "note": "笔记", "definition": "定义", "theorem": "定理",
    ]
    return map[kind] ?? kind
}

func shortestDate(_ iso: String?) -> String {
    guard let iso, iso.count >= 16 else { return iso ?? "" }
    let start = iso.index(iso.startIndex, offsetBy: 5)
    let end = iso.index(iso.startIndex, offsetBy: 16)
    return String(iso[start..<end]).replacingOccurrences(of: "T", with: " ")
}

struct Chip: View {
    let text: String
    var bg: Color = .cmMint
    var fg: Color = .cmGreen

    var body: some View {
        Text(text)
            .font(.system(size: 11.5, weight: .medium))
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(bg)
            .foregroundColor(fg)
            .clipShape(RoundedRectangle(cornerRadius: 7, style: .continuous))
    }
}

struct KindChip: View {
    let kind: String
    var body: some View {
        Chip(text: kindLabel(kind), bg: Color(cmHex: 0xEEF0E8), fg: Color(cmHex: 0x546357))
    }
}

extension View {
    func cmCard(padding: CGFloat = 18) -> some View {
        self
            .padding(padding)
            .background(Color.cmPaper)
            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .stroke(Color.cmLine, lineWidth: 1)
            )
            .shadow(color: Color.black.opacity(0.05), radius: 12, x: 0, y: 6)
    }
}

struct CMPrimaryButtonStyle: ButtonStyle {
    var small = false
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: small ? 12.5 : 13.5, weight: .semibold))
            .padding(.horizontal, small ? 10 : 14)
            .padding(.vertical, small ? 5 : 7)
            .foregroundColor(.white)
            .background(Color.cmGreen.opacity(configuration.isPressed ? 0.82 : 1))
            .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
            .opacity(configuration.isPressed ? 0.92 : 1)
    }
}

struct CMSecondaryButtonStyle: ButtonStyle {
    var small = false
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: small ? 12.5 : 13.5, weight: .semibold))
            .padding(.horizontal, small ? 10 : 13)
            .padding(.vertical, small ? 5 : 7)
            .foregroundColor(.cmGreen)
            .background(configuration.isPressed ? Color(csRGB: 0.94, 0.96, 0.93) : Color.cmPaper)
            .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 9, style: .continuous)
                    .stroke(Color.cmLineStrong, lineWidth: 1)
            )
    }
}

struct CMGhostButtonStyle: ButtonStyle {
    var small = false
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: small ? 12 : 13, weight: .medium))
            .padding(.horizontal, small ? 9 : 12)
            .padding(.vertical, small ? 4 : 6)
            .foregroundColor(.cmMuted)
            .background(configuration.isPressed ? Color.cmMint.opacity(0.7) : Color.clear)
            .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 8, style: .continuous)
                    .stroke(Color.cmLine, lineWidth: 1)
            )
    }
}

struct SmallLinkButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 11.5, weight: .medium))
            .foregroundColor(.cmGreen)
            .underline(color: Color.cmGreen.opacity(0.35))
            .opacity(configuration.isPressed ? 0.65 : 1)
    }
}

// A tiny helper because SwiftUI doesn't expose Color(red:green:blue:) shorthand for sRGB doubles.
private extension Color {
    init(csRGB r: CGFloat, _ g: CGFloat, _ b: CGFloat) {
        self.init(.sRGB, red: Double(r), green: Double(g), blue: Double(b), opacity: 1)
    }
}
