import AppKit
import SwiftUI
import WebKit

/// Rich text + LaTeX for note bodies and assistant answers.
/// WKWebView is used only as an in-app text layout surface: the page is bundled
/// locally (KaTeX 0.19.1), all note text is HTML-escaped, and the page has a
/// strict CSP. There is no browser window, remote script or network request.
struct MathMarkdownView: NSViewRepresentable {
    let markdown: String
    var fontSize: CGFloat = 14.5
    @Binding var height: CGFloat

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let controller = WKUserContentController()
        controller.add(context.coordinator, name: "cmSize")
        config.userContentController = controller
        let web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = context.coordinator
        web.setValue(false, forKey: "drawsBackground")
        web.underPageBackgroundColor = .clear
        context.coordinator.webView = web
        if let url = Bundle.main.url(forResource: "math_page", withExtension: "html", subdirectory: "math") {
            context.coordinator.allowedDir = url.deletingLastPathComponent()
            web.loadFileURL(url, allowingReadAccessTo: url.deletingLastPathComponent())
        } else {
            web.loadHTMLString("<html><body></body></html>", baseURL: nil)
        }
        context.coordinator.currentMarkdown = markdown
        context.coordinator.currentFontSize = fontSize
        return web
    }

    func updateNSView(_ nsView: WKWebView, context: Context) {
        context.coordinator.parent = self
        context.coordinator.currentMarkdown = markdown
        context.coordinator.currentFontSize = fontSize
        context.coordinator.applyIfNeeded()
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
        var parent: MathMarkdownView
        weak var webView: WKWebView?
        var allowedDir: URL?
        var loaded = false
        var currentMarkdown = ""
        var currentFontSize: CGFloat = 14.5
        private var appliedMarkdown: String?
        private var appliedFontSize: CGFloat?

        init(_ parent: MathMarkdownView) {
            self.parent = parent
        }

        func userContentController(_ userContentController: WKUserContentController,
                                   didReceive message: WKScriptMessage) {
            guard message.name == "cmSize", let n = message.body as? NSNumber else { return }
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                let h = max(20, CGFloat(truncating: n))
                if abs(self.parent.height - h) > 0.5 {
                    self.parent.height = h
                }
            }
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            loaded = true
            appliedMarkdown = nil
            applyIfNeeded()
        }

        func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            if let url = navigationAction.request.url, let allowedDir {
                if url.isFileURL && url.path.hasPrefix(allowedDir.path) {
                    decisionHandler(.allow)
                } else if navigationAction.navigationType == .other && url.scheme == "about" {
                    decisionHandler(.allow)
                } else {
                    decisionHandler(.cancel)
                }
            } else if navigationAction.navigationType == .other {
                decisionHandler(.allow)
            } else {
                decisionHandler(.cancel)
            }
        }

        func applyIfNeeded() {
            guard loaded, let web = webView else { return }
            if appliedMarkdown == currentMarkdown && appliedFontSize == currentFontSize { return }
            appliedMarkdown = currentMarkdown
            appliedFontSize = currentFontSize
            let quoted = Self.jsStringLiteral(currentMarkdown)
            let size = String(format: "%.2f", Double(currentFontSize))
            web.evaluateJavaScript("window.cmRender(\(quoted), \(size));", completionHandler: nil)
        }

        private static func jsStringLiteral(_ s: String) -> String {
            if let data = try? JSONSerialization.data(withJSONObject: [s]),
               let arr = String(data: data, encoding: .utf8) {
                return String(arr.dropFirst().dropLast())
            }
            return "\"\""
        }
    }
}

struct MathMarkdownBlock: View {
    let markdown: String
    var fontSize: CGFloat = 14.5
    @State private var height: CGFloat = 70

    var body: some View {
        MathMarkdownView(markdown: markdown, fontSize: fontSize, height: $height)
            .frame(maxWidth: .infinity)
            .frame(height: height)
    }
}
