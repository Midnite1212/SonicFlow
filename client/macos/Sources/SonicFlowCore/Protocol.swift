import Foundation

/// Server messages from `/v1/dictate`; see docs/PROTOCOL.md.
public enum ServerMessage: Equatable {
    public struct Timings: Decodable, Equatable {
        public let asrFinalizeMs: Double
        public let cleanupMs: Double
        public let totalMs: Double

        enum CodingKeys: String, CodingKey {
            case asrFinalizeMs = "asr_finalize_ms"
            case cleanupMs = "cleanup_ms"
            case totalMs = "total_ms"
        }
    }

    case partial(text: String)
    public struct Models: Decodable, Equatable {
        public let asr: String
        public let cleanup: String

        public var label: String { cleanup == "none" ? asr : "\(asr) · \(cleanup)" }
    }

    /// `models` is nil from engines that predate it.
    case final(raw: String, text: String, timings: Timings, models: Models?)
    case error(message: String)

    private struct Envelope: Decodable {
        let type: String
        let text: String?
        let raw: String?
        let message: String?
        let timings: Timings?
        let models: Models?
    }

    public static func decode(_ json: String) -> ServerMessage? {
        guard let envelope = try? JSONDecoder().decode(Envelope.self, from: Data(json.utf8)) else {
            return nil
        }
        switch envelope.type {
        case "partial":
            return .partial(text: envelope.text ?? "")
        case "final":
            guard let timings = envelope.timings else { return nil }
            return .final(
                raw: envelope.raw ?? "", text: envelope.text ?? "", timings: timings, models: envelope.models
            )
        case "error":
            return .error(message: envelope.message ?? "")
        default:
            return nil
        }
    }

    /// With `selection` the stop is a command: the engine rewrites the selection as the spoken
    /// instruction asks. `style` replaces the one sent with `start`.
    public static func stop(selection: String? = nil, style: WritingStyle? = nil) -> String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        var payload = ["type": "stop"]
        payload["selection"] = selection
        payload["style"] = style?.rawValue
        return String(decoding: try! encoder.encode(payload), as: UTF8.self)
    }
}
