import Foundation
import Testing

@testable import SonicFlowCore

@Test func styleResolvesOverrideThenBuiltInThenDefault() {
    var preferences = StylePreferences()
    #expect(preferences.style(for: "com.tinyspeck.slackmacgap") == .casual)
    #expect(preferences.style(for: "com.apple.mail") == .standard)
    #expect(preferences.style(for: nil) == .standard)

    preferences.defaultStyle = .lowercase
    #expect(preferences.style(for: "com.apple.mail") == .lowercase)

    let slack = StylePreferences.builtIn[0]
    preferences.set(.standard, for: slack)
    #expect(preferences.style(for: slack.bundleID) == .standard)
    preferences.remove(slack.bundleID)
    #expect(preferences.style(for: slack.bundleID) == .casual)
}

@Test func siteStyleMatchesTheMostSpecificHost() {
    var preferences = StylePreferences()
    #expect(preferences.siteStyle(for: "mail.google.com") == nil)
    preferences.set(.casual, forSite: "google.com")
    preferences.set(.lowercase, forSite: "chat.google.com")
    #expect(preferences.siteStyle(for: "Mail.Google.com") == .casual)
    #expect(preferences.siteStyle(for: "chat.google.com") == .lowercase)
    #expect(preferences.siteStyle(for: "notgoogle.com") == nil)
    #expect(preferences.siteStyle(for: nil) == nil)
    preferences.set(.standard, forSite: "google.com")
    #expect(preferences.sites.map(\.host) == ["chat.google.com", "google.com"])
    preferences.removeSite("chat.google.com")
    #expect(preferences.siteStyle(for: "chat.google.com") == .standard)
}

@Test func siteHostComesFromWhateverWasTyped() {
    #expect(SiteStyle.host(from: " https://www.GitHub.com/pulls ") == "github.com")
    #expect(SiteStyle.host(from: "mail.google.com") == "mail.google.com")
    #expect(SiteStyle.host(from: "localhost") == nil)
    #expect(SiteStyle.host(from: "") == nil)
}

@Test func stylesSavedBeforeWebsitesStillDecode() throws {
    let saved = #"{"defaultStyle":"casual","overrides":[]}"#
    let decoded = try JSONDecoder().decode(StylePreferences.self, from: Data(saved.utf8))
    #expect(decoded.defaultStyle == .casual)
    #expect(decoded.sites.isEmpty)
}

@Test func listedShowsInstalledBuiltInsMergedWithOverrides() {
    var preferences = StylePreferences()
    preferences.set(.lowercase, for: AppStyle(bundleID: "com.apple.Notes", name: "Notes", style: .standard))
    preferences.set(.standard, for: StylePreferences.builtIn[0])
    let installed: Set = ["com.tinyspeck.slackmacgap", "com.apple.Terminal"]
    let listed = preferences.listed { installed.contains($0) }
    #expect(listed.map(\.name) == ["Notes", "Slack", "Terminal"])
    #expect(listed.map(\.style) == [.lowercase, .standard, .casual])
}

@Test func preferencesRoundTripAndStartMessageCarriesStyle() throws {
    var preferences = StylePreferences()
    preferences.defaultStyle = .casual
    let decoded = try JSONDecoder().decode(
        StylePreferences.self, from: JSONEncoder().encode(preferences)
    )
    #expect(decoded == preferences)
    let json = StartMessage.json(app: nil, style: .casual, dictionary: [], snippets: [])
    #expect(json == #"{"dictionary":[],"snippets":[],"style":"casual","type":"start"}"#)
}
