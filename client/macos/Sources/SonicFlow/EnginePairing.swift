import CryptoKit
import Foundation
import Security
import SonicFlowCore

/// Trusts a paired engine's self-signed certificate only if its SHA-256 matches the pairing code.
final class PinnedTrust: NSObject, URLSessionTaskDelegate {
    private let sha256: String

    init(sha256: String) {
        self.sha256 = sha256
    }

    static func evaluate(
        _ challenge: URLAuthenticationChallenge, pinned sha256: String?
    ) -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
            let trust = challenge.protectionSpace.serverTrust
        else { return (.performDefaultHandling, nil) }
        guard let sha256,
            let leaf = (SecTrustCopyCertificateChain(trust) as? [SecCertificate])?.first
        else { return (.cancelAuthenticationChallenge, nil) }
        let digest = SHA256.hash(data: SecCertificateCopyData(leaf) as Data)
            .map { String(format: "%02x", $0) }.joined()
        return digest == sha256 ? (.useCredential, URLCredential(trust: trust)) : (.cancelAuthenticationChallenge, nil)
    }

    func urlSession(
        _ session: URLSession, task: URLSessionTask, didReceive challenge: URLAuthenticationChallenge
    ) async -> (URLSession.AuthChallengeDisposition, URLCredential?) {
        Self.evaluate(challenge, pinned: sha256)
    }
}

/// The pairing code holds the engine's token, so it is kept in a file only the user can read.
/// The Keychain asks again after every rebuild, because it ties an item to one exact build of an
/// app that has no Apple team.
enum PairingStore {
    private static let file = "pairing.json"
    private static let keychainItem: [String: Any] = [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: "com.sonicflow.app.engine",
        kSecAttrAccount as String: "paired-engine",
    ]

    static func load() -> EngineEndpoint? {
        (Storage.load(String.self, from: file) ?? movedFromKeychain()).flatMap(EngineEndpoint.init(pairingCode:))
    }

    static func save(_ code: String) {
        Storage.save(code, to: file)
    }

    static func remove() {
        Storage.remove(file)
    }

    /// A pairing saved by an earlier version leaves the Keychain once the file holds it.
    private static func movedFromKeychain() -> String? {
        var result: AnyObject?
        var lookup = keychainItem
        lookup[kSecReturnData as String] = true
        guard SecItemCopyMatching(lookup as CFDictionary, &result) == errSecSuccess,
            let data = result as? Data
        else { return nil }
        let code = String(decoding: data, as: UTF8.self)
        save(code)
        if Storage.load(String.self, from: file) == code { SecItemDelete(keychainItem as CFDictionary) }
        return code
    }
}
