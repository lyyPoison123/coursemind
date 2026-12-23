import Foundation

struct APIError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

private struct NoteResponse: Decodable {
    let note: NoteDetail
}

final class APIClient {
    let base: URL

    init(baseURL: URL = URL(string: "http://127.0.0.1:8765/")!) {
        self.base = baseURL
    }

    private let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    private func makeURL(_ path: String, query: [URLQueryItem] = []) -> URL? {
        guard let baseURL = URL(string: path, relativeTo: base)?.absoluteURL,
              var comps = URLComponents(url: baseURL, resolvingAgainstBaseURL: false) else {
            return nil
        }
        if !query.isEmpty { comps.queryItems = query }
        return comps.url
    }

    private func errorMessage(in data: Data) -> String? {
        guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        if let ok = obj["ok"] as? Bool, ok == false {
            return (obj["error"] as? String) ?? "请求失败"
        }
        return nil
    }

    private func send<T: Decodable>(_ request: URLRequest) async throws -> T {
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await URLSession.shared.data(for: request)
        } catch {
            throw APIError(message: "连接不上本地服务（请确认 cm 后端已启动）：\(error.localizedDescription)")
        }
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            throw APIError(message: errorMessage(in: data) ?? "请求失败（HTTP \(http.statusCode)）")
        }
        if let message = errorMessage(in: data) {
            throw APIError(message: message)
        }
        do {
            return try decoder.decode(T.self, from: data)
        } catch {
            throw APIError(message: "返回数据无法解析：\(error.localizedDescription)")
        }
    }

    private func get<T: Decodable>(_ path: String, query: [URLQueryItem] = []) async throws -> T {
        guard let url = makeURL(path, query: query) else { throw APIError(message: "无效的本地地址") }
        var request = URLRequest(url: url)
        request.httpMethod = "GET"
        request.timeoutInterval = 20
        return try await send(request)
    }

    private func postJSON<T: Decodable>(_ path: String, body: [String: Any], timeout: TimeInterval = 900) async throws -> T {
        guard let url = makeURL(path) else { throw APIError(message: "无效的本地地址") }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: body)
        request.timeoutInterval = timeout
        return try await send(request)
    }

    private func upload<T: Decodable>(_ path: String, query: [URLQueryItem], data: Data, timeout: TimeInterval = 600) async throws -> T {
        guard let url = makeURL(path, query: query) else { throw APIError(message: "无效的本地地址") }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.httpBody = data
        request.timeoutInterval = timeout
        return try await send(request)
    }

    // MARK: endpoints

    func health() async -> Bool {
        guard let url = makeURL("api/health") else { return false }
        var request = URLRequest(url: url)
        request.timeoutInterval = 1.5
        do {
            let (_, response) = try await URLSession.shared.data(for: request)
            return (response as? HTTPURLResponse)?.statusCode == 200
        } catch {
            return false
        }
    }

    func state() async throws -> StateResponse {
        try await get("api/state")
    }

    func note(id: String) async throws -> NoteDetail {
        let response: NoteResponse = try await get("api/note", query: [URLQueryItem(name: "id", value: id)])
        return response.note
    }

    func attachmentText(id: String) async throws -> AttachmentDetailResponse {
        try await get("api/attachment", query: [URLQueryItem(name: "id", value: id)])
    }

    func attach(ownerType: String, ownerId: String, fileURL: URL) async throws -> AttachResponse {
        let data: Data
        do { data = try Data(contentsOf: fileURL) }
        catch { throw APIError(message: "读不了文件 \(fileURL.lastPathComponent)：\(error.localizedDescription)") }
        let query = [
            URLQueryItem(name: "owner_type", value: ownerType),
            URLQueryItem(name: "owner_id", value: ownerId),
            URLQueryItem(name: "filename", value: fileURL.lastPathComponent),
        ]
        return try await upload("api/attach", query: query, data: data)
    }

    func importLecture(fileURL: URL) async throws -> ImportResponse {
        let data: Data
        do { data = try Data(contentsOf: fileURL) }
        catch { throw APIError(message: "读不了文件 \(fileURL.lastPathComponent)：\(error.localizedDescription)") }
        let query = [URLQueryItem(name: "filename", value: fileURL.lastPathComponent)]
        return try await upload("api/import", query: query, data: data, timeout: 120)
    }

    func sourceDetail(id: String) async throws -> SourceDetail {
        let response: SourceDetailResponse = try await get("api/source", query: [URLQueryItem(name: "id", value: id)])
        return response.source
    }

    func addSourceNote(sourceId: String, timeMs: Int, text: String) async throws -> SourceNote? {
        let response: SourceNoteResponse = try await postJSON("api/source/note", body: [
            "source_id": sourceId,
            "time_ms": timeMs,
            "text": text,
        ], timeout: 60)
        return response.note
    }

    func deleteSourceNote(id: Int) async throws {
        let _: SourceNoteDeleteResponse = try await postJSON("api/source/note/delete", body: ["id": id], timeout: 60)
    }

    func transcribe(fileURL: URL, title: String, course: String, date: String) async throws -> TranscribeResponse {
        try await postJSON("api/transcribe", body: [
            "path": fileURL.path,
            "title": title,
            "course": course,
            "date": date,
        ], timeout: 7200)
    }

    func preview(sourceId: String) async throws -> SyncPreviewResponse {
        try await postJSON("api/sync/preview", body: ["source_id": sourceId])
    }

    func apply(previewId: String) async throws -> ApplyResponse {
        try await postJSON("api/sync/apply", body: ["preview_id": previewId])
    }

    func discard(previewId: String) async throws {
        let _: BasicResponse = try await postJSON("api/sync/discard", body: ["preview_id": previewId], timeout: 60)
    }

    func ask(question: String) async throws -> AskResponse {
        try await postJSON("api/ask", body: ["question": question])
    }
}
