import ApplicationServices
import Foundation

/// The website in an app's focused window, read through Accessibility (already granted for
/// pasting). Only the host is kept, and it is never logged.
enum BrowserTab {
    private static let budget: TimeInterval = 0.25
    private static let maxElements = 300

    static func host(pid: pid_t) -> String? {
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, Float(budget))
        guard let focused = value(app, kAXFocusedWindowAttribute),
            CFGetTypeID(focused) == AXUIElementGetTypeID()
        else { return nil }
        let window = focused as! AXUIElement
        // Safari names the page on its window; Chromium browsers only on the web area inside.
        if let host = webHost(value(window, kAXDocumentAttribute)) { return host }
        var remaining = maxElements
        return webAreaHost(in: window, deadline: Date().addingTimeInterval(budget), remaining: &remaining)
    }

    private static func webAreaHost(in element: AXUIElement, deadline: Date, remaining: inout Int) -> String? {
        remaining -= 1
        guard remaining > 0, Date() < deadline else { return nil }
        if value(element, kAXRoleAttribute) as? String == "AXWebArea" {
            return webHost(value(element, kAXURLAttribute))
        }
        for child in value(element, kAXChildrenAttribute) as? [AXUIElement] ?? [] {
            if let host = webAreaHost(in: child, deadline: deadline, remaining: &remaining) { return host }
        }
        return nil
    }

    private static func value(_ element: AXUIElement, _ attribute: String) -> AnyObject? {
        var value: AnyObject?
        return AXUIElementCopyAttributeValue(element, attribute as CFString, &value) == .success ? value : nil
    }

    private static func webHost(_ value: AnyObject?) -> String? {
        let url = value as? URL ?? (value as? String).flatMap(URL.init(string:))
        guard let url, ["http", "https"].contains(url.scheme) else { return nil }
        return url.host
    }
}
