// Fork addition: the text visible in an app's front window, read from a
// screenshot with on-device text recognition (Vision). Labs › Screen
// vocabulary uses it beside the Accessibility read, which sees little of a
// web page or a long list. Nothing is saved: the image and its text live only
// for the call.

import CoreGraphics
import Foundation
import ScreenCaptureKit
import Vision

private final class Answer: @unchecked Sendable {
    var text: String?
}

/// Whether macOS already lets Hex record the screen. Never prompts.
@_cdecl("hex_screen_text_allowed")
public func hexScreenTextAllowed() -> Bool {
    CGPreflightScreenCaptureAccess()
}

/// Asks macOS for Screen Recording once; macOS shows its own prompt the first
/// time and nothing afterwards.
@_cdecl("hex_screen_text_request")
public func hexScreenTextRequest() {
    _ = CGRequestScreenCaptureAccess()
}

/// The recognized text of `pid`'s front window, one line per text block, or
/// nil without permission, without a window, or after `timeoutMs`. The caller
/// frees it with `hex_screen_text_free`.
@_cdecl("hex_screen_text")
public func hexScreenText(_ pid: Int32, _ timeoutMs: Int32) -> UnsafeMutablePointer<CChar>? {
    guard CGPreflightScreenCaptureAccess() else { return nil }
    let semaphore = DispatchSemaphore(value: 0)
    let answer = Answer()
    let task = Task.detached(priority: .userInitiated) {
        answer.text = await windowText(pid: pid)
        semaphore.signal()
    }
    if semaphore.wait(timeout: .now() + .milliseconds(Int(timeoutMs))) == .timedOut {
        task.cancel()
        return nil
    }
    guard let text = answer.text, !text.isEmpty else { return nil }
    return strdup(text)
}

@_cdecl("hex_screen_text_free")
public func hexScreenTextFree(_ string: UnsafeMutablePointer<CChar>?) {
    free(string)
}

private func windowText(pid: Int32) async -> String? {
    do {
        let content = try await SCShareableContent.excludingDesktopWindows(
            false, onScreenWindowsOnly: true)
        // Windows come front to back; the first ordinary one of the app is
        // the one the person is looking at.
        guard
            let window = content.windows.first(where: {
                $0.owningApplication?.processID == pid && $0.windowLayer == 0
                    && $0.frame.width >= 200 && $0.frame.height >= 100
            })
        else { return nil }
        let filter = SCContentFilter(desktopIndependentWindow: window)
        let scale = min(CGFloat(filter.pointPixelScale), 2)
        // Small text needs the display's own pixels; a very wide window is
        // capped so recognition stays quick.
        let shrink = min(1, 3200 / max(1, window.frame.width * scale))
        let configuration = SCStreamConfiguration()
        configuration.width = max(1, Int(window.frame.width * scale * shrink))
        configuration.height = max(1, Int(window.frame.height * scale * shrink))
        configuration.showsCursor = false
        let image = try await SCScreenshotManager.captureImage(
            contentFilter: filter, configuration: configuration)
        guard !Task.isCancelled else { return nil }
        return readLines(in: image)
    } catch {
        return nil
    }
}

private func readLines(in image: CGImage) -> String? {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    // Language correction pulls names and identifiers toward dictionary
    // words, and names are what this read is for.
    request.usesLanguageCorrection = false
    let handler = VNImageRequestHandler(cgImage: image, options: [:])
    do {
        try handler.perform([request])
    } catch {
        return nil
    }
    // Reading order, top to bottom and then left to right (Vision's origin is
    // the bottom left): the refiner sees only the first 350 words.
    let observations = (request.results ?? []).sorted {
        let (a, b) = ($0.boundingBox, $1.boundingBox)
        if abs(a.midY - b.midY) > min(a.height, b.height) / 2 { return a.midY > b.midY }
        return a.minX < b.minX
    }
    let lines = observations.compactMap { $0.topCandidates(1).first?.string }
    return lines.joined(separator: "\n")
}
